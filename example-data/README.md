# Example data

What the tools working on databases (the migration, the migration check, Migration check input) are tried with when no Dataverse is at hand: two local databases of example rows (Legacy and Cloud), and every resource of the tools made of them. Added to a workspace as many times as wanted, each time an instance (`small-1`, `medium-2`), removed whole whatever was changed in it. The design: [`doc/dmt_impl_example.md`](../doc/dmt_impl_example.md).

Everything of it lies here, whatever its language:

```text
example-data/
  data/                    the tables of the small example's two databases (migration-small-legacy.yaml,
                           migration-small-cloud.yaml), read by both versions
  python/dmt_example/      the python version: build.py (an instance made, removed, made again),
                           migration_small.py, migration_medium.py (the two types), check_input.py (the
                           versioned check plan an instance adds to the input workspace)
  rust-example/            the Rust version (the crate dmt-example of the Cargo workspace): instance.rs,
                           migration_small.rs, migration_medium.rs with migration_medium_table.rs,
                           check_input.rs
```

- **Both make the same rows**: the rows are seeded, and the Rust version draws its numbers as python's `random.Random` draws them, in the same order (`rust-common/base/src/py_random.rs`). `TestExample` of `backend/tests/test_rust_parity.py` holds the two to each other.
- **The python package lies apart from the backend**: the backend finds it here in the checkout (`backend/dmt/example_package.py`), and every build carries it beside the backend, as `resources/backend/dmt_example/` with its tables in `data/` (`app/script-build/electron-builder-*.json`, `rust-app/script-build/run-build.js`).
- **A file of a type is named by what the type is for, then the type** (`migration_small`; a data file with hyphens, `migration-small-legacy.yaml`, as python and Rust take no hyphen in a module's name). A type for something else later (a plugin's) stands beside them the same way. The ids of the types stay `small` and `medium`: they name the instances in workspaces (`small-1`).
- A change to one version is made in the other in the same change.

The Migration check execution tool has a demonstration of its own (`rust-check-exec/core/src/demo/`): simulated databases served to it, not this.
