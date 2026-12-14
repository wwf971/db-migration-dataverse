//! What every Rust program of db-migration-tool stands on (doc/dmt_impl_rust.md#rust-common): the
//! error every layer answers with its code (`{ code, message, data }`), values of JSON read and
//! compared, ids, YAML read as values.
//!
//! ```text
//! error   Error { code, message, data }, the codes (-1 invalid … -5 external), Result
//! value   texts, numbers and truths read out of values; rows; canonical JSON for hashes
//! guid    GUIDs as Dataverse writes them
//! yaml    yaml_read, yaml_value, format_number_of
//! yaml_dump  a value written as the python backend writes YAML (PyYAML's safe_dump), byte for byte;
//!            yaml_dump_block: texts of several lines as blocks, as a plan is compared line by line
//! difflib    python's difflib.SequenceMatcher (no junk): matching blocks, opcodes, ratio
//! json_text  a value written as the python backend writes JSON (json.dumps), byte for byte
//! xml        XML read and written as python's ElementTree reads and writes it, refused in expat's words
//! py_random  python's random.Random, number for number: seeded rows made the same by either backend
//! ```

pub mod difflib;
pub mod error;
pub mod guid;
pub mod json_text;
pub mod py_random;
pub mod value;
pub mod xml;
pub mod yaml;
pub mod yaml_dump;
