//! What every Rust program of db-migration-tool stands on (doc/dmt_impl_rust.md#rust-common): the
//! error every layer answers with its code (`{ code, message, data }`), values of JSON read and
//! compared, ids, YAML read as values.
//!
//! ```text
//! error   Error { code, message }, the codes (-1 invalid … -5 external), Result
//! value   texts, numbers and truths read out of values; rows; canonical JSON for hashes
//! guid    GUIDs as Dataverse writes them
//! yaml    yaml_read, yaml_value, format_number_of
//! ```

pub mod error;
pub mod guid;
pub mod value;
pub mod yaml;
