//! A FetchXML query read page by page, whatever the method (backend/dmt/driver/fetchxml.py,
//! doc/dmt_impl_connection.md#fetchxml): what the drivers share of it.
//!
//! ```text
//! Driver::fetch_page(xml, page, size, cookie) -> FetchPage { rowList, isMore, cookie }   (webapi.rs)
//! row            { value: { key: raw }, text: { key: what is shown } }
//! key            a column of the first table by its logical name; of a linked table alias.column; an aggregate
//!                or an attribute given an alias by that alias
//! fetch_entity(xml)                     the logical name of the first table of a query; refused when none
//! fetch_paged(xml, page, size, cookie)  the query asking for one page: count, page and paging-cookie set on
//!                                       <fetch>; a query with top answers its rows at once, unchanged
//! record_row(record)                    a record of the Web API as a row
//! cookie_of(annotation)                 the paging cookie of an answer, as the next page is asked with it
//! ```

use serde_json::{Map, Value, json};

use super::DriverError;
use dmt_base::value::py_str;
use dmt_base::xml::{Element, parse};

pub const FORMATTED: &str = "@OData.Community.Display.V1.FormattedValue";
pub const PAGING_COOKIE: &str = "@Microsoft.Dynamics.CRM.fetchxmlpagingcookie";
pub const MORE_RECORDS: &str = "@Microsoft.Dynamics.CRM.morerecords";
/// the dot between an alias and a column, as the Web API may write it in the name of a property
const DOT_ENCODED: &str = "_x002e_";
pub const PAGE_SIZE_MAX: i64 = 5000;

/// one page a query answered
#[derive(Debug, Clone, Default)]
pub struct FetchPage {
    /// each { value, text }
    pub row_list: Vec<Value>,
    pub is_more: bool,
    pub cookie: Option<String>,
}

impl FetchPage {
    pub fn to_value(&self) -> Value {
        json!({ "rowList": self.row_list, "isMore": self.is_more, "cookie": self.cookie })
    }
}

pub fn fetch_parse(fetch_xml: &str) -> Result<Element, DriverError> {
    let fetch = parse(fetch_xml.trim()).map_err(|error| DriverError::new(format!("the FetchXML is not well formed: {error}"), 400))?;
    if fetch.tag != "fetch" {
        return Err(DriverError::new("a FetchXML query starts with <fetch>", 400));
    }
    Ok(fetch)
}

pub fn fetch_entity(fetch_xml: &str) -> Result<String, DriverError> {
    let fetch = fetch_parse(fetch_xml)?;
    match fetch.find("entity").and_then(|entity| entity.get("name")).filter(|name| !name.is_empty()) {
        Some(name) => Ok(name.to_lowercase()),
        None => Err(DriverError::new("the query names no entity", 400)),
    }
}

/// the query asking for one page; a query with top answers its rows at once, unchanged
pub fn fetch_paged(fetch_xml: &str, page: i64, page_size: i64, cookie: Option<&str>) -> Result<String, DriverError> {
    let mut fetch = fetch_parse(fetch_xml)?;
    if fetch.get("top").is_some() {
        return Ok(fetch.to_text());
    }
    fetch.set("count", &page_size.clamp(1, PAGE_SIZE_MAX).to_string());
    fetch.set("page", &page.max(1).to_string());
    match cookie.filter(|said| !said.is_empty()) {
        Some(said) => fetch.set("paging-cookie", said),
        None => fetch.remove("paging-cookie"),
    }
    Ok(fetch.to_text())
}

/// a record of the Web API as a row: a lookup by its column, an alias's dot written out again; what is shown of a
/// value kept when it says more than the value
pub fn record_row(record: &Map<String, Value>) -> Value {
    let mut value = Map::new();
    let mut text: Vec<(String, String)> = Vec::new();
    for (name, held) in record {
        if name.starts_with('@') {
            continue;
        }
        let (base, annotation) = match name.split_once('@') {
            Some((base, annotation)) => (base, Some(annotation)),
            None => (name.as_str(), None),
        };
        let column = match base.strip_prefix('_').and_then(|rest| rest.strip_suffix("_value")).filter(|inner| !inner.is_empty()) {
            Some(inner) => inner,
            None => base,
        };
        let key = column.replace(DOT_ENCODED, ".");
        match annotation {
            None => {
                if !held.is_null() {
                    value.insert(key, held.clone());
                }
            }
            Some(annotation) if format!("@{annotation}") == FORMATTED && !held.is_null() && held.as_str() != Some("") => {
                let shown = py_str(held);
                match text.iter_mut().find(|(known, _)| *known == key) {
                    Some(found) => found.1 = shown,
                    None => text.push((key, shown)),
                }
            }
            Some(_) => {}
        }
    }
    let text: Map<String, Value> = text
        .into_iter()
        .filter(|(key, shown)| value.get(key).map(py_str).unwrap_or_else(|| "None".into()) != *shown)
        .map(|(key, shown)| (key, json!(shown)))
        .collect();
    json!({ "value": value, "text": text })
}

/// the paging cookie inside the annotation of an answer: <cookie pagenumber="2" pagingcookie="…" />, its cookie
/// encoded twice
pub fn cookie_of(annotation: Option<&Value>) -> Option<String> {
    let said = annotation?.as_str().filter(|said| !said.is_empty())?;
    let held = parse(said).ok()?.get("pagingcookie").filter(|held| !held.is_empty())?.to_string();
    let once = percent_encoding::percent_decode_str(&held).decode_utf8_lossy().into_owned();
    Some(percent_encoding::percent_decode_str(&once).decode_utf8_lossy().into_owned())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_page_is_asked_as_python_asks_it() {
        let xml = "<fetch><entity name=\"new_unit\"><attribute name=\"new_number\"/></entity></fetch>";
        assert_eq!(fetch_paged(xml, 2, 11, None).unwrap(), "<fetch count=\"11\" page=\"2\"><entity name=\"new_unit\"><attribute name=\"new_number\" /></entity></fetch>");
        assert_eq!(fetch_paged("<fetch top=\"3\" paging-cookie=\"x\"><entity name=\"a\"/></fetch>", 2, 7, None).unwrap(), "<fetch top=\"3\" paging-cookie=\"x\"><entity name=\"a\" /></fetch>");
        assert_eq!(fetch_entity(xml).unwrap(), "new_unit");
        assert!(fetch_entity("<fetch><entity").unwrap_err().message.starts_with("the FetchXML is not well formed: unclosed token"));
        let row = record_row(json!({ "@odata.etag": "x", "new_number": "101", "_new_areaid_value": "A1", "_new_areaid_value@OData.Community.Display.V1.FormattedValue": "North",
                                      "p_x002e_new_name": "P", "new_name@OData.Community.Display.V1.FormattedValue": "same", "new_name": "same" }).as_object().unwrap());
        assert_eq!(row, json!({ "value": { "new_number": "101", "new_areaid": "A1", "p.new_name": "P", "new_name": "same" }, "text": { "new_areaid": "North" } }));
        assert_eq!(cookie_of(Some(&json!("<cookie pagenumber=\"2\" pagingcookie=\"%253ccookie%2520page%253d%25221%2522%253e\" />"))).as_deref(), Some("<cookie page=\"1\">"));
    }
}
