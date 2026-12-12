//! HTTP/1.1 as the backend speaks it (doc/dmt_impl_api.md#transports): a request read from a connection,
//! an answer written to it, and a request sent to the python backend the serve passes calls to. Only
//! what the transport needs: a body is said by its Content-Length (a body sent in chunks is refused), a
//! connection is kept while the client keeps it.
//!
//! A thread a connection, its requests one after the other: the pages hold several connections at once,
//! a call may take long (a scan, a run started), and none waits for another. (A server whose threads are
//! shared by connections lets one wait for another: tiny_http did, `rust-check-exec/core/src/demo/server.rs`.)

use std::io::{BufRead, BufReader, Read, Write};
use std::net::{Ipv4Addr, TcpStream};
use std::time::Duration;

/// the most a line of the head, or the whole head, may hold
const HEAD_MAX: usize = 64 * 1024;

pub struct Request {
    pub method: String,
    /// the path with its query, as the request line says it
    pub target: String,
    pub header_list: Vec<(String, String)>,
    pub body: Vec<u8>,
    /// the client keeps the connection for its next request
    pub is_kept: bool,
}

impl Request {
    pub fn header(&self, name: &str) -> Option<&str> {
        self.header_list.iter().find(|(key, _)| key.eq_ignore_ascii_case(name)).map(|(_, value)| value.as_str())
    }

    /// the path without its query
    pub fn path(&self) -> &str {
        self.target.split('?').next().unwrap_or("")
    }
}

/// what reading a connection gave
pub enum RequestRead {
    Request(Request),
    /// the client let the connection go
    Closed,
    /// what came is no request this server reads: the status to answer and why
    Bad(u16, String),
}

/// the next request of a connection
pub fn request_read(reader: &mut BufReader<TcpStream>) -> RequestRead {
    let mut line = String::new();
    // the empty lines a client may send between requests
    loop {
        line.clear();
        match reader.by_ref().take(HEAD_MAX as u64).read_line(&mut line) {
            Ok(0) | Err(_) => return RequestRead::Closed,
            Ok(_) if line.trim().is_empty() => continue,
            Ok(_) => break,
        }
    }
    let part_list: Vec<&str> = line.trim_end().split(' ').collect();
    let [method, target, version] = part_list[..] else { return RequestRead::Bad(400, format!("Bad request syntax ({:?})", line.trim_end())) };
    if !version.starts_with("HTTP/1.") {
        return RequestRead::Bad(505, format!("Invalid HTTP version ({version})"));
    }
    let mut header_list = Vec::new();
    let mut head_size = line.len();
    loop {
        let mut header = String::new();
        match reader.by_ref().take(HEAD_MAX as u64).read_line(&mut header) {
            Ok(0) | Err(_) => return RequestRead::Closed,
            Ok(size) => head_size += size,
        }
        if head_size > HEAD_MAX {
            return RequestRead::Bad(431, "the head of the request is too long".into());
        }
        let header = header.trim_end();
        if header.is_empty() {
            break;
        }
        let Some((key, value)) = header.split_once(':') else { return RequestRead::Bad(400, format!("a line of the head is no header ({header:?})")) };
        header_list.push((key.trim().to_string(), value.trim().to_string()));
    }
    let mut request = Request { method: method.to_string(), target: target.to_string(), header_list, body: Vec::new(), is_kept: false };
    let connection = request.header("Connection").map(str::to_ascii_lowercase).unwrap_or_default();
    request.is_kept = if version == "HTTP/1.0" { connection == "keep-alive" } else { connection != "close" };
    if request.header("Transfer-Encoding").is_some_and(|value| !value.eq_ignore_ascii_case("identity")) {
        return RequestRead::Bad(411, "a body is sent with its Content-Length".into());
    }
    let length = match request.header("Content-Length").map(str::trim) {
        None | Some("") => 0,
        Some(text) => match text.parse::<usize>() {
            Ok(length) => length,
            Err(_) => return RequestRead::Bad(400, "Content-Length is a number".into()),
        },
    };
    request.body = vec![0; length];
    if reader.read_exact(&mut request.body).is_err() {
        return RequestRead::Closed;
    }
    RequestRead::Request(request)
}

pub fn reason_of(status: u16) -> &'static str {
    match status {
        200 => "OK",
        204 => "No Content",
        400 => "Bad Request",
        401 => "Unauthorized",
        404 => "Not Found",
        405 => "Method Not Allowed",
        411 => "Length Required",
        431 => "Request Header Fields Too Large",
        500 => "Internal Server Error",
        501 => "Not Implemented",
        502 => "Bad Gateway",
        505 => "HTTP Version Not Supported",
        _ => "Status",
    }
}

/// an answer written whole: its status, its headers beside the length and those every answer of the
/// backend carries (a page of another origin, the window's, may call it: the token is what guards it),
/// its body (none for HEAD)
pub fn answer_write(stream: &mut TcpStream, status: u16, header_list: &[(String, String)], body: &[u8], is_head: bool, is_kept: bool) -> std::io::Result<()> {
    let mut head = format!("HTTP/1.1 {status} {}\r\n", reason_of(status));
    for (key, value) in header_list {
        head.push_str(&format!("{key}: {value}\r\n"));
    }
    head.push_str(&format!("Content-Length: {}\r\n", body.len()));
    head.push_str("Access-Control-Allow-Origin: *\r\nAccess-Control-Allow-Headers: Content-Type, X-Dmt-Token\r\nAccess-Control-Allow-Methods: GET, POST, OPTIONS\r\n");
    if !is_kept {
        head.push_str("Connection: close\r\n");
    }
    head.push_str("\r\n");
    stream.write_all(head.as_bytes())?;
    if !is_head {
        stream.write_all(body)?;
    }
    stream.flush()
}

/// what a server answered a request sent to it
pub struct Answer {
    pub status: u16,
    pub header_list: Vec<(String, String)>,
    pub body: Vec<u8>,
}

impl Answer {
    pub fn header(&self, name: &str) -> Option<&str> {
        self.header_list.iter().find(|(key, _)| key.eq_ignore_ascii_case(name)).map(|(_, value)| value.as_str())
    }
}

/// a request sent to a server of this machine (the python backend), a connection of its own, and its
/// answer read whole. No time limit: a call takes as long as its api does
pub fn request_send(port: u16, method: &str, target: &str, header_list: &[(&str, &str)], body: &[u8]) -> std::io::Result<Answer> {
    let mut stream = TcpStream::connect((Ipv4Addr::LOCALHOST, port))?;
    let _ = stream.set_nodelay(true);
    let _ = stream.set_write_timeout(Some(Duration::from_secs(60)));
    let mut head = format!("{method} {target} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nConnection: close\r\nContent-Length: {}\r\n", body.len());
    for (key, value) in header_list {
        head.push_str(&format!("{key}: {value}\r\n"));
    }
    head.push_str("\r\n");
    stream.write_all(head.as_bytes())?;
    stream.write_all(body)?;
    stream.flush()?;
    let mut reader = BufReader::new(stream);
    let invalid = |what: String| std::io::Error::new(std::io::ErrorKind::InvalidData, what);
    let mut line = String::new();
    reader.read_line(&mut line)?;
    let status = line.split(' ').nth(1).and_then(|code| code.parse::<u16>().ok()).ok_or_else(|| invalid(format!("no status line: {:?}", line.trim_end())))?;
    let mut answer = Answer { status, header_list: Vec::new(), body: Vec::new() };
    loop {
        let mut header = String::new();
        if reader.read_line(&mut header)? == 0 {
            break;
        }
        let header = header.trim_end();
        if header.is_empty() {
            break;
        }
        if let Some((key, value)) = header.split_once(':') {
            answer.header_list.push((key.trim().to_string(), value.trim().to_string()));
        }
    }
    match answer.header("Content-Length").and_then(|text| text.trim().parse::<usize>().ok()) {
        Some(length) => {
            answer.body = vec![0; length];
            reader.read_exact(&mut answer.body)?;
        }
        // the connection is closed after the answer: what is left is its body
        None => {
            reader.read_to_end(&mut answer.body)?;
        }
    }
    Ok(answer)
}
