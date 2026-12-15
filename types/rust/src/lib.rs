//! The type system (../README.md), in Rust: what a type is and how it is declared (one file a version), what an
//! item of it must hold, what it is made of, the types narrowed from it, how its versions read each other. General:
//! it names nothing of the program using it. It answers as the python one does (`../python/type_system/`), word for
//! word; the two are held together by the cases (`../case/`, run by `tests/case.rs`).
//!
//! ```text
//! schema.rs   the schema: the keywords of the language, a value checked against it, the places given to other types
//! set.rs      TypeSet: the types of a program and every question asked of them
//! ```

pub mod schema;
pub mod set;

pub use schema::{EVERY, place_join, place_value_list, py_eq, schema_check, schema_keyword_problem, schema_part_list};
pub use set::{
    HOW_AS_OLDER, HOW_NARROWED, HOW_NO, HOW_PART, HOW_SAME, HOW_UPGRADE, TypeDeclareError, TypeSet, ref_of, ref_parse, where_holds, yaml_value_of,
};
