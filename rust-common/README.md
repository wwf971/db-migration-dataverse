# rust-common

The libraries more than one Rust program of db-migration-tool uses: the Migration check execution tool (`../rust-check-exec/`) and the Rust version of the app (`../rust-core/`, `../rust-check/`, …). Each is a crate `dmt-{name}` in a folder of its own, a member of the Cargo workspace at the root of the repository (`../Cargo.toml`), named there in `[workspace.dependencies]`.

| folder | crate | what |
| --- | --- | --- |
| `base/` | `dmt-base` | errors and their codes (`{ code, message, data }`), values, GUIDs, YAML read as values; YAML and JSON written with python's very text (`yaml_dump`, `yaml_dump_block`: texts of several lines as blocks, `json_text`); python's `difflib.SequenceMatcher` (`difflib`) |
| `logic/` | `dmt-logic` | logic expressions: AND, OR and NOT over the leaves of an owner |
| `etl/` | `dmt-etl` | the operators of a value, values compared, row filters |
| `driver/` | `dmt-driver` | connections, sign-in, the Dataverse Web API, how much a run asks of a database at once; a local database of the app read in the process (the method `local`) |
| `pack/` | `dmt-pack` | packs: a locked pack checked file by file; a pack written (pack.yaml, its entries, locked: lock.yaml) |
| `check/` | `dmt-check` | what a check action means: the input format, a plan file read, a plan compiled, an action run |

**A part is written once**: a Rust program needing what is here takes it from here; what a crate lacks is added to it; what one program alone uses stays in that program. Each has its python counterpart in `../backend/dmt/`, and the two mean the same (`../rust-check-exec/tests/reference_test.py`). Why, and how the Rust version of the app is ported: [`../doc/dmt_impl_rust.md`](../doc/dmt_impl_rust.md).
