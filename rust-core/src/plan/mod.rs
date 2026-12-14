//! What every plan shares (doc/dmt_core_plan.md), as python's `dmt/plan/`: a check plan and a migration plan
//! are each one document kept in versions, working on tables of their own, depending by name on what they
//! name and resolved against it.
//!
//! ```text
//! depend    what a plan expects of what it names; what is not found as expected, an abnormality
//! table     the tables of a plan, in versions; a table held against its database as read
//! choice    option set mappings: options paired by value, then by label
//! resolve   a plan against what it depends on: its parameters followed, its tables looked up and held
//!           against their databases as read, what its users expect held against what they read
//! take      tables taken into a plan: copied once from a database as read, another table, a definition
//! tables    the tables of a plan worked on, whatever kind of plan it is (its users: PlanUsers)
//! document  a plan as one document in versions: its draft, saved, discarded, checked out, its versions named
//! compare   two versions of a plan compared: as lines of their text, its actions (table maps) matched
//! ```

pub mod choice;
pub mod compare;
pub mod depend;
pub mod document;
pub mod resolve;
pub mod table;
pub mod tables;
pub mod take;
