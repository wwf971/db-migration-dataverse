//! The operators of a value, values compared, row filters (doc/dmt_impl_etl_ops.md): what the check
//! actions judge a row with. One module here as in the backend of the other tools (backend/dmt/etl),
//! each function doing what its namesake does there.

pub mod compare;
pub mod filter;
pub mod op;
