//! The error every layer answers to say why something is refused, with the codes the other tools of
//! db-migration-tool use (doc/dmt_impl_api.md#answers): an api answers `{ code, message, data }`,
//! code 0 a success, a negative code what kind of refusal.

use serde_json::Value;
use std::fmt;

pub const CODE_OK: i32 = 0;
/// the request is wrong: a value missing, of the wrong form
pub const CODE_INVALID: i32 = -1;
/// what it names does not exist
pub const CODE_NOT_FOUND: i32 = -2;
/// the state does not allow it now: running, exists already
pub const CODE_CONFLICT: i32 = -3;
/// never allowed
pub const CODE_REFUSED: i32 = -4;
/// a system outside the tool failed: a database, the network, the disk
pub const CODE_EXTERNAL: i32 = -5;

#[derive(Debug, Clone)]
pub struct Error {
    pub code: i32,
    pub message: String,
    /// what the answer carries beside the message (null mostly): what was found in the way, a trace
    pub data: Value,
}

pub type Result<T> = std::result::Result<T, Error>;

impl Error {
    pub fn new(code: i32, message: impl Into<String>) -> Self {
        Error { code, message: message.into(), data: Value::Null }
    }

    /// the same refusal, carrying data in its answer
    pub fn with_data(mut self, data: Value) -> Self {
        self.data = data;
        self
    }
}

pub fn invalid(message: impl Into<String>) -> Error {
    Error::new(CODE_INVALID, message)
}

pub fn not_found(message: impl Into<String>) -> Error {
    Error::new(CODE_NOT_FOUND, message)
}

pub fn conflict(message: impl Into<String>) -> Error {
    Error::new(CODE_CONFLICT, message)
}

pub fn refused(message: impl Into<String>) -> Error {
    Error::new(CODE_REFUSED, message)
}

pub fn external(message: impl Into<String>) -> Error {
    Error::new(CODE_EXTERNAL, message)
}

impl fmt::Display for Error {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(&self.message)
    }
}

impl std::error::Error for Error {}

impl From<std::io::Error> for Error {
    fn from(error: std::io::Error) -> Self {
        external(format!("the disk refused: {error}"))
    }
}
