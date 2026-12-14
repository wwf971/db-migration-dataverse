//! Reaching a database (doc/dmt_impl_connection.md#drivers): the Dataverse Web API, which an
//! on-premises database and the online one both expose, and a local database of the app. What is above speaks of tables, columns and
//! rows; a url, a query and a token are here alone.
//!
//! ```text
//! connection.rs   a connection as its resource file says it; the secrets typed for it
//! auth.rs         how a connection authenticates: none, bearer, basic, ntlm, an app of Entra ID,
//!                 a person's Microsoft account
//! webapi.rs       the driver: who_am_i, the definition of a table, rows a page at a time in the
//!                 order of their ids, rows by their ids; retrying what fails for a reason that passes
//! local.rs        the method local: a local database (schema.json, data.sqlite) read in the process,
//!                 what the examples and the tests of the app check against
//! write.rs        what the migration writes (records created, updated, associations), and what it asks to
//!                 find what is there (rows by their columns, how many a table holds)
//! schema.rs       what the database says of itself (backend/dmt/driver/webapi.py, base.py): the names of
//!                 its tables, its option sets, its tables with their columns, keys and relationships
//! fetchxml.rs     a FetchXML query read page by page, whatever the method: the page asked, a record as a row
//! local_fetch.rs  a FetchXML query answered by a local database, as Dataverse answers one
//! ```

pub mod auth;
pub mod connection;
pub mod fetchxml;
pub mod local;
pub mod local_fetch;
pub mod schema;
pub mod webapi;
pub mod write;

use std::fmt;
use std::sync::Arc;
use std::sync::atomic::{AtomicBool, Ordering};
use std::time::Duration;

/// what a database, or the way to it, refused
#[derive(Debug, Clone)]
pub struct DriverError {
    pub message: String,
    pub status: u16,
    pub code: String,
    /// a reason that passes: the network, a 429, a 5xx. Asked again
    pub is_transient: bool,
    /// seconds a 429 said to wait
    pub retry_after: Option<f64>,
    /// the run was asked to stop: nothing failed
    pub is_stopped: bool,
}

impl DriverError {
    pub fn new(message: impl Into<String>, status: u16) -> Self {
        DriverError { message: message.into(), status, code: String::new(), is_transient: false, retry_after: None, is_stopped: false }
    }

    pub fn transient(message: impl Into<String>, status: u16) -> Self {
        DriverError { is_transient: true, ..DriverError::new(message, status) }
    }

    pub fn stopped() -> Self {
        DriverError { is_stopped: true, ..DriverError::new("stopped", 0) }
    }
}

impl fmt::Display for DriverError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(&self.message)
    }
}

impl std::error::Error for DriverError {}

/// a request to stop, shared by whoever works for one run: asked before every request and while waiting
#[derive(Debug, Clone, Default)]
pub struct Stop(Arc<AtomicBool>);

impl Stop {
    pub fn new() -> Self {
        Stop(Arc::new(AtomicBool::new(false)))
    }

    pub fn ask(&self) {
        self.0.store(true, Ordering::SeqCst);
    }

    pub fn is_asked(&self) -> bool {
        self.0.load(Ordering::SeqCst)
    }

    pub fn check(&self) -> Result<(), DriverError> {
        if self.is_asked() { Err(DriverError::stopped()) } else { Ok(()) }
    }

    /// waits, a little at a time, and stops waiting when asked to stop
    pub fn wait(&self, seconds: f64) -> Result<(), DriverError> {
        let mut left = seconds.max(0.0);
        while left > 0.0 {
            self.check()?;
            let step = left.min(0.2);
            std::thread::sleep(Duration::from_secs_f64(step));
            left -= step;
        }
        self.check()
    }
}
pub mod throughput;

use serde::Serialize;

/// a column asked of a side: a lookup is read by the id it holds, and with the primary name of
/// the record it refers to when a rule wants it
#[derive(Debug, Clone, Serialize, PartialEq)]
#[serde(rename_all = "camelCase")]
pub struct ReadColumn {
    pub logical: String,
    pub is_lookup: bool,
    pub is_name_wanted: bool,
}
