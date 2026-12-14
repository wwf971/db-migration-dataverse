//! The example data of db-migration-tool in Rust (its python version: `example-data/python/dmt_example/`, doc/dmt_impl_example.md):
//! resources made of example data, so the tools working on databases can be seen working with no Dataverse at hand. There are several
//! types of example, and each is added as many times as wanted, an instance each time ({type}-{n}: small-1, medium-2).
//!
//! ```text
//! instance                 an instance made (its local databases, its resources in a data folder of their own, its
//!                          files), removed whole, made again; a new workspace holding one
//! migration_small          the type small, for the migration and the migration check: seven tables, about a hundred
//!                          rows (python's migration_small.py)
//! migration_medium         the type medium: thirty-six tables, several thousand rows (python's migration_medium.py; its
//!                          tables in migration_medium_table)
//! check_input              what an instance adds to the input workspace of Migration check input: a versioned check
//!                          plan (python's check_input.py)
//! ```
//!
//! A file of a type is named by what the type is for, then the type (migration_small), so a type for something else
//! later (a plugin's) stands beside them the same way. The rows are seeded as python seeds them (dmt-base
//! `py_random.rs`): an instance holds the same rows whichever backend made it. The apis: example/add, example/create,
//! example/reset, example/remove (example/list is rust-core's, `data_folder.rs`).

pub mod check_input;
pub mod instance;
pub mod migration_medium;
pub mod migration_medium_table;
pub mod migration_small;

use serde_json::Value;

use dmt_base::error::{Result, invalid};
use dmt_base::value::{text_of, truthy};
use dmt_core::api::{ApiContext, ApiEntry, Registry, may, need, param_of, text_param};
use dmt_core::fileio::path_absolute;
use dmt_core::project::{PROJECT_FILE_NAME, home_project_dir, project_of, recent_add};

macro_rules! entry {
    ($name:expr, $description:expr, $is_project:expr, [$($param:expr),*], $call:expr) => {
        ApiEntry { name: $name, description: $description, is_project: $is_project, param_list: const { &[$($param),*] }, is_open: false, call: $call }
    };
}

pub fn api_register(registry: &mut Registry) {
    let list = [
        entry!(
            "example/create",
            "a new workspace in a folder, holding an instance of an example (the command line: dmt example create DIR); without dir, in the data folder (project/example, example-2, ...)",
            false,
            [may("dir"), may("type"), may("isWebApi")],
            api_create
        ),
        entry!(
            "example/add",
            "an instance of a type of example added to the workspace (small-1, medium-2): its resources in a data folder of their own, its files in example/{instance}/; a type is added as many times as wanted",
            true,
            [may("type"), may("isWebApi")],
            api_add
        ),
        entry!("example/reset", "an example instance removed and made again as it was made: what was changed or made in it is gone", true, [need("instance")], api_reset),
        entry!(
            "example/remove",
            "an example instance taken away whole: its data folder (whatever was changed or made in it), its files, its run data; nothing else names it. Refused while an execution of it runs",
            true,
            [need("instance")],
            api_remove
        ),
    ];
    for entry in list {
        registry.add(entry);
    }
}

fn type_of(param: &Value) -> Result<String> {
    let said = text_param(param, "type")?;
    Ok(if said.is_empty() && param_of(param, "type").is_none() { "small".into() } else { said })
}

fn api_create(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let mut dir = text_param(param, "dir")?;
    if dir.is_empty() {
        let mut count = 1;
        let name_of = |count: i32| if count == 1 { "example".to_string() } else { format!("example-{count}") };
        while home_project_dir(&ctx.home).join(name_of(count)).exists() {
            count += 1;
        }
        dir = home_project_dir(&ctx.home).join(name_of(count)).to_string_lossy().into_owned();
    }
    if std::path::Path::new(&dir).join(PROJECT_FILE_NAME).exists() {
        return Err(invalid(format!("{dir} is a project already")));
    }
    let out = instance::example_create(&ctx.home, &path_absolute(&dir), &type_of(param)?, truthy(param_of(param, "isWebApi")))?;
    recent_add(&ctx.home, std::path::Path::new(&text_of(&out["project"]["root"])))?;
    Ok(out)
}

fn api_add(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let project = project_of(ctx.project_root.as_deref())?;
    instance::example_add(&project, &type_of(param)?, truthy(param_of(param, "isWebApi")), None)
}

fn api_reset(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let project = project_of(ctx.project_root.as_deref())?;
    instance::example_reset(&project, &text_param(param, "instance")?)
}

fn api_remove(ctx: &ApiContext, param: &Value) -> Result<Value> {
    let project = project_of(ctx.project_root.as_deref())?;
    instance::example_remove(&project, &text_param(param, "instance")?)
}
