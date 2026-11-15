<!-- The example workspace. Parent document: dmt_impl.md -->

# The Example Workspace: Design

`dmt example create DIR` (or *Example resources…* in the menu of the app) makes a workspace of example data, so everything can be seen working with no Dataverse at hand: two databases read, a migration schema made from them with what a person decided, a plan, an execution of it to run, pause, kill and resume, diagrams held and imported. **Every resource it makes lies in the partition `example` of the workspace object** ([dmt_core.md](dmt_core.md#where-it-is-kept)), so it is kept by git, marked wherever it is drawn, and hidden by the config `example.isHidden`.

```text
dmt/example/database-legacy.yaml, database-cloud.yaml   the tables of the two databases, in the neutral form
dmt/example/build.py
  seed_rows              the rows of Legacy, and what Cloud has already
  example_schema_decide  what a person decided in the schema beyond what the names told
  example_create         the workspace, as below
```

| | |
| --- | --- |
| Example Legacy (the source) | a local database: 6 users (`CORP\…`), 10 areas, their N:N, 20 masters, N members, N properties, 2N rooms |
| Example Cloud (the target) | a local database: 5 of the 6 users (UPNs, other ids) and an admin, 10 of the 20 masters (other ids), 2 of the areas with the same ids (one the same, one renamed) |
| connections | to each database one of its API system: local ones, or with `--webapi` the mock Web API (45201 and 45202: `dmt local serve local-db/source --port 45201`); then scans, schema and plan are left to a person, as a database must be served to be read |
| Example accounts | a pool of four connections to the target |
| readings | *Scan: every table* and the option sets (global and local, with their columns) of each database; a canvas of a person on the source |
| Example migration | a schema of Legacy into Cloud, its 7 tables frozen with what Cloud has: users found by their sign-in name (`upn`), masters found by code and the others created, members, properties and rooms by id with their columns decided (a constant, option set maps, a local option set mapped by the column, `check-length`, columns 移管対象外), the N:N as associations |
| Example plan | 4 ranges a table, 50 records a page, a manual action before the migration |
| Example execution | of the plan, the target bound to the pool |
| diagrams | *How a record is migrated* (held, attached to the plan); two imported from `doc/explain.md` of the workspace's own doc page (a source `./doc`), attached to the schema |

**An example names no real system, and says it is an example.** Its source is `Legacy`, its target `Cloud`, the resources are named `Example …`; their ids are the tool's.

The records meant to fail or to meet something, so the logs have something to show: a member whose town is longer than Cloud holds (`check-length`: failed), a property with no name (Cloud requires one: failed) and its two rooms (their property is missing: failed), the areas of the user Cloud lacks (no record found by key: failed), an area Cloud has renamed (a conflict, never overwritten), an area Cloud has the same (same), the masters Cloud has (found by code: same). Everything else is created; a second execution of the same plan creates nothing.
