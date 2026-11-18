<!-- The example workspace. Parent document: dmt_impl.md -->

# The Example Data: Design

**The example data is a data folder of the workspace, managed by the tool** ([dmt_core.md](dmt_core.md#where-it-is-kept)): everything needed to see the tool work with no Dataverse at hand, added to the workspace a person works in, beside their own data, and reset or removed as a whole. Two databases read, a migration schema made from them with what a person decided, a plan, an execution of it to run, pause, kill and resume, a check plan with an execution already run and its report, diagrams held and imported.

- **Its resources lie in the partition `example` of the workspace object**, so they are kept by git, marked wherever they are drawn (EXAMPLE), and shown or hidden together (the config `example.isHidden`).
- **What it is made of beside its items lies in one folder of the workspace, `example/`**: its local databases (`example/local-db/source`, `example/local-db/target`), its documents (`example/doc/explain.md`, the place its imported diagrams come from), and `example.yaml` (when it was made, with how many rows, through which API system, whether it was finished).
- **Added, reset, removed as a whole** (`example/add`, `example/reset`, `example/remove`; in the app, *Settings › Example data*; `dmt example add | reset | remove | show`). Added twice is refused. Reset removes it and adds it again as it was made (its rows, its API system), with new ids. Remove takes the partition (its items and their versions, gone from the disk: what a partition holds is managed as a whole, nothing is kept marked deleted), what the entry of the object says of its databases, its run data (`run/example/`) and the folder `example/`; it is refused while an execution of the example runs. What was made from an example resource lies in its partition and goes with it; the other data folders stay as they are.
- **An example of the layout before** (made before it had a folder of its own: its local databases in `local-db/` of the workspace, its document as `doc/explain.md`) is taken away the same way: the folders its local connections read (none a connection of your data reads), and the document when it is the example's text.
- `dmt example create DIR` makes a new workspace holding the example (for the command line, and the tests).

```text
dmt/example/database-legacy.yaml, database-cloud.yaml   the tables of the two databases, in the neutral form
dmt/example/build.py
  seed_rows              the rows of Legacy, and what Cloud has already
  example_schema_decide  what a person decided in the schema beyond what the names told
  example_check_create   the check plan, showing each way a rule may be said, and its execution, run
  example_add            the example added to a workspace, as below
  example_remove, example_reset, example_state
  example_create         a new workspace holding it
```

| | |
| --- | --- |
| Example Legacy (the source) | a local database: 6 users (`CORP\…`), 10 areas, their N:N, 20 masters, N members, N properties, 2N rooms |
| Example Cloud (the target) | a local database: 5 of the 6 users (UPNs, other ids) and an admin, 10 of the 20 masters (other ids), 2 of the areas with the same ids (one the same, one renamed) |
| connections | to each database one of its API system: local ones, or with `--webapi` the mock Web API (45201 and 45202: `dmt local serve example/local-db/source --port 45201`); then scans, schema and plan are left to a person, as a database must be served to be read |
| Example accounts | a pool of four connections to the target |
| readings | *Scan: every table* and the option sets (global and local, with their columns) of each database; a canvas of a person on the source |
| Example migration | a schema of Legacy into Cloud, its 7 tables frozen with what Cloud has: users found by their sign-in name (`upn`), masters found by code and the others created, members, properties and rooms by id with their columns decided (a constant, option set maps, a local option set mapped by the column, `check-length`, columns 移管対象外), the N:N as associations |
| Example plan | 4 ranges a table, 50 records a page, a manual action before the migration |
| Example execution | of the plan, the target bound to the pool |
| Example check | a check plan made from the schema ([chk_impl.md](chk_impl.md)): its two databases and the schema as parameters, batches of 100 rows, an action per table map taking its rules by reference; **the users** written in the action (found by their sign-in name through the operator `upn`, only the on-premises accounts with a name: a filter of *and* and *not*; the name compared through `nfkc` on both sides, the mail through a replacement); **the members** with their rules written into the action and the contact method through an option set map of the plan's own; the properties counted as well (`row-count`) |
| Example check execution | of that plan, run when the example is made, **before the migration**: 16 rows the same (an area, the masters and the users found by their keys), one different (the area Cloud renamed), the rest missing; its report is an item under it. After the migration execution has run, a new execution of the same plan finds the rows the migration created the same |
| diagrams | *How a record is migrated* (held, attached to the plan); two imported from `example/doc/explain.md` (a source `./example/doc`), attached to the schema |

**An example names no real system, and says it is an example.** Its source is `Legacy`, its target `Cloud`, the resources are named `Example …`; their ids are the tool's.

The records meant to fail or to meet something, so the logs have something to show: a member whose town is longer than Cloud holds (`check-length`: failed), a property with no name (Cloud requires one: failed) and its two rooms (their property is missing: failed), the areas of the user Cloud lacks (no record found by key: failed), an area Cloud has renamed (a conflict, never overwritten), an area Cloud has the same (same), the masters Cloud has (found by code: same). Everything else is created; a second execution of the same plan creates nothing.
