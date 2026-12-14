//! The tutorial of the tool (`dmt/docpage/tutorial.py`, doc/dmt_impl_tutorial.md): a doc page outside the tool
//! (db-migration-doc, its portal Tutorial), shown in the tool's window and never built into it.
//!
//! The tool depends on it by place and by name only: where it may be is the setting tutorial.sourceList (tried in
//! order: a url of a page served, a folder of a static build, the html file of one), which of its portals is shown is
//! tutorial.portal. A place that does not answer is said with why, the next is tried, and when none answers the tool
//! says so and goes on without it.
//!
//! ```text
//! tutorial_find(home)                 the first place that answers, and what was tried before it
//! tutorial_static_get(home, path)     a file of the first static build found, served by the transport at
//!                                     /tutorial/{path} (a build opened in a frame needs an http origin)
//! ```

use serde_json::{Value, json};
use std::io::{Read, Write};
use std::net::{TcpStream, ToSocketAddrs};
use std::path::{Path, PathBuf};
use std::time::Duration;

use dmt_base::error::Result;

use crate::docpage::tool_main_dir;
use crate::fileio::path_absolute;

/// how long a url is waited for: a page served beside the tool answers at once, a place nobody serves is refused at
/// once; this bounds a place that hangs
const URL_TIMEOUT: Duration = Duration::from_millis(1500);
const STATIC_ROUTE: &str = "/tutorial/";

/// the places of tutorial.sourceList as the tool reads them: { source, kind, location }, kind url | build (a folder
/// holding index.html) | file (an html file); relative paths from the folder of the tool
fn source_list(home: &Path) -> Result<Vec<Value>> {
    let config = crate::config::config_get(home)?;
    let main = tool_main_dir().unwrap_or_default();
    let mut out = Vec::new();
    for source in config["tutorial"]["sourceList"].as_array().into_iter().flatten() {
        let text = dmt_base::value::py_str(source).trim().to_string();
        let lower = text.to_lowercase();
        if lower.starts_with("http://") || lower.starts_with("https://") {
            out.push(json!({ "source": text, "kind": "url", "location": text }));
            continue;
        }
        let expanded = if text == "~" || text.starts_with("~/") || text.starts_with("~\\") { path_absolute(&text) } else { PathBuf::from(&text) };
        let path = path_absolute(&main.join(expanded).to_string_lossy());
        let kind = if lower.ends_with(".html") || lower.ends_with(".htm") { "file" } else { "build" };
        out.push(json!({ "source": text, "kind": kind, "location": path.to_string_lossy() }));
    }
    Ok(out)
}

/// an error of the system in python's words: [Errno 61] Connection refused
fn os_said(error: &std::io::Error) -> String {
    match error.raw_os_error() {
        Some(code) => {
            let text = error.to_string();
            let text = text.split(" (os error").next().unwrap_or(&text).trim_end_matches('.').to_string();
            if cfg!(windows) { format!("[WinError {code}] {text}") } else { format!("[Errno {code}] {text}") }
        }
        None if error.kind() == std::io::ErrorKind::TimedOut || error.kind() == std::io::ErrorKind::WouldBlock => "timed out".into(),
        None => error.to_string(),
    }
}

/// '' when a page answers at the url, else why not
fn url_why(url: &str) -> String {
    let lower = url.to_lowercase();
    if lower.starts_with("https://") {
        let client = reqwest::blocking::Client::builder().timeout(URL_TIMEOUT).build();
        return match client.and_then(|client| client.get(url).send()) {
            Ok(answer) if answer.status().as_u16() < 400 => String::new(),
            Ok(answer) => format!("it answers http {}", answer.status().as_u16()),
            Err(error) => format!("nothing answers there ({error})"),
        };
    }
    let rest = &url[7..];
    let (authority, path) = match rest.find('/') {
        Some(at) => (&rest[..at], &rest[at..]),
        None => (rest, "/"),
    };
    let (host, port) = match authority.rsplit_once(':').filter(|(_, port)| port.chars().all(|c| c.is_ascii_digit()) && !port.is_empty()) {
        Some((host, port)) => (host.trim_matches(['[', ']']), port.parse::<u16>().unwrap_or(80)),
        None => (authority.trim_matches(['[', ']']), 80),
    };
    let address_list: Vec<_> = match (host, port).to_socket_addrs() {
        Ok(found) => found.collect(),
        Err(error) => return format!("nothing answers there ({})", os_said(&error)),
    };
    let mut last: Option<std::io::Error> = None;
    for address in address_list {
        match TcpStream::connect_timeout(&address, URL_TIMEOUT) {
            Ok(mut stream) => {
                let _ = stream.set_read_timeout(Some(URL_TIMEOUT));
                let _ = stream.set_write_timeout(Some(URL_TIMEOUT));
                let asked = format!("GET {path} HTTP/1.1\r\nHost: {authority}\r\nUser-Agent: Python-urllib\r\nConnection: close\r\n\r\n");
                if let Err(error) = stream.write_all(asked.as_bytes()) {
                    return format!("nothing answers there ({})", os_said(&error));
                }
                let mut head = [0u8; 64];
                return match stream.read(&mut head) {
                    Ok(count) => {
                        let line = String::from_utf8_lossy(&head[..count]).to_string();
                        let status = line.split_whitespace().nth(1).and_then(|said| said.parse::<u16>().ok()).unwrap_or(0);
                        if status != 0 && status < 400 { String::new() } else { format!("it answers http {status}") }
                    }
                    Err(error) => format!("nothing answers there ({})", os_said(&error)),
                };
            }
            Err(error) => last = Some(error),
        }
    }
    format!("nothing answers there ({})", last.map(|error| os_said(&error)).unwrap_or_else(|| "no address".into()))
}

/// '' when a place holds the tutorial, else why not
fn place_why(one: &Value) -> String {
    let location = one["location"].as_str().unwrap_or("");
    match one["kind"].as_str() {
        Some("url") => url_why(location),
        Some("file") => {
            if Path::new(location).is_file() {
                String::new()
            } else {
                "no such file".into()
            }
        }
        _ if !Path::new(location).is_dir() => "no such folder".into(),
        _ if Path::new(location).join("index.html").is_file() => String::new(),
        _ => "the folder holds no index.html (no static build)".into(),
    }
}

/// the first place that holds the tutorial, the portal to show, and what was tried before it: { isFound, found:
/// { source, kind, location, path } | None, portal, triedList }. path is where the tool's window opens it
pub fn tutorial_find(home: &Path) -> Result<Value> {
    let config = crate::config::config_get(home)?;
    let portal = config["tutorial"]["portal"].as_str().filter(|one| !one.is_empty()).map(str::trim).unwrap_or("").to_string();
    let mut tried_list = Vec::new();
    for mut one in source_list(home)? {
        let why = place_why(&one);
        if !why.is_empty() {
            one["why"] = json!(why);
            tried_list.push(one);
            continue;
        }
        let path = match one["kind"].as_str() {
            Some("url") => one["location"].as_str().unwrap_or("").to_string(),
            Some("build") => format!("{STATIC_ROUTE}index.html"),
            _ => format!("{STATIC_ROUTE}{}", Path::new(one["location"].as_str().unwrap_or("")).file_name().map(|name| name.to_string_lossy().into_owned()).unwrap_or_default()),
        };
        one["path"] = json!(path);
        return Ok(json!({ "isFound": true, "found": one, "portal": portal, "triedList": tried_list }));
    }
    Ok(json!({ "isFound": false, "found": null, "portal": portal, "triedList": tried_list }))
}

/// the first static build or html file among the places: (folder, the file of /tutorial/ alone)
fn static_root(home: &Path) -> Option<(PathBuf, String)> {
    for one in source_list(home).ok()? {
        if one["kind"] == "url" || !place_why(&one).is_empty() {
            continue;
        }
        let location = PathBuf::from(one["location"].as_str().unwrap_or(""));
        if one["kind"] == "file" {
            let name = location.file_name().map(|name| name.to_string_lossy().into_owned()).unwrap_or_default();
            return Some((location.parent().map(Path::to_path_buf).unwrap_or_default(), name));
        }
        return Some((location, "index.html".into()));
    }
    None
}

/// python's mimetypes.guess_type of a file's name
fn media_of(path: &Path) -> &'static str {
    let extension = path.extension().map(|one| one.to_string_lossy().to_lowercase()).unwrap_or_default();
    match extension.as_str() {
        "html" | "htm" => "text/html",
        "js" | "mjs" => "text/javascript",
        "css" => "text/css",
        "json" => "application/json",
        "svg" => "image/svg+xml",
        "png" => "image/png",
        "jpg" | "jpeg" => "image/jpeg",
        "gif" => "image/gif",
        "webp" => "image/webp",
        "avif" => "image/avif",
        "ico" => "image/x-icon",
        "woff" => "font/woff",
        "woff2" => "font/woff2",
        "ttf" => "font/ttf",
        "otf" => "font/otf",
        "eot" => "application/vnd.ms-fontobject",
        "wasm" => "application/wasm",
        "txt" => "text/plain",
        "csv" => "text/csv",
        "xml" => "application/xml",
        "pdf" => "application/pdf",
        "zip" => "application/zip",
        "mp4" => "video/mp4",
        "webm" => "video/webm",
        _ => "application/octet-stream",
    }
}

/// the bytes and the media type of a file of the static build, by its path under /tutorial/; None when there is no
/// build, or the path leaves it or names nothing
pub fn tutorial_static_get(home: &Path, sub_path: &str) -> Option<(Vec<u8>, String)> {
    let (folder, file_default) = static_root(home)?;
    let relative = sub_path.split('?').next().unwrap_or("").split('#').next().unwrap_or("").trim_start_matches('/');
    let relative = if relative.is_empty() { file_default.as_str() } else { relative };
    let folder_real = std::fs::canonicalize(&folder).ok()?;
    let joined = relative.split('/').filter(|part| !part.is_empty()).fold(folder_real.clone(), |path, part| path.join(part));
    let path = std::fs::canonicalize(&joined).ok()?;
    if path != folder_real && !path.starts_with(&folder_real) {
        return None;
    }
    if !path.is_file() {
        return None;
    }
    let data = std::fs::read(&path).ok()?;
    let mut media = media_of(&path).to_string();
    if media.starts_with("text/") || ["application/javascript", "application/json", "image/svg+xml"].contains(&media.as_str()) {
        media.push_str("; charset=utf-8");
    }
    Some((data, media))
}
