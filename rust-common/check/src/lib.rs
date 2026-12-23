//! What a check action means (doc/chk_impl.md, doc/dmt_impl_rust.md#rust-common): the input format
//! (`dmt.check-input/1`), a plan file read and chosen, a plan compiled into actions, an action run
//! against two databases. Used by every Rust program running a check: the Migration check execution
//! tool (rust-check-exec) and the migration check of the app (rust-check). Its python counterpart is
//! dmt/check_input/input_format.py, dmt/check/ and dmt/plan/: both must mean the same
//! (rust-check-exec/tests/reference_test.py).
//!
//! ```text
//! format    the input format: its kinds, its keys, a resource read and checked
//! plan      a plan file (a pack, a versioned plan) read; a plan chosen, its hash
//! compile   a plan compiled: tables, column rules, how a row finds its row, the actions
//! action    one action run: rows read in pages, compared, what was found
//! pipeline  a column compared through steps: an expression of comparisons, the records its steps read
//! sides     the rows of an action that are not the same, side by side
//! sides_excel   those rows as an Excel workbook: a sheet an action, after a summary
//! row       one row of an action whole: read again, every column, each pair judged again
//! ```

pub mod action;
pub mod compile;
pub mod format;
pub mod pipeline;
pub mod plan;
pub mod row;
pub mod sides;
pub mod sides_excel;
