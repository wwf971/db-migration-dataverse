<!-- The example project. Parent document: dmt_impl.md -->

# The Example Project: Design

`dmt example create DIR` (or the projects page of the app) makes a project of example data, so everything can be seen working with no Dataverse at hand: deriving a plan, executing it step by step, pausing, killing and resuming it, verifying it, over the local databases or the mock Web API.

```text
dmt/example/schema-illustration.yaml   the items of /example of the illustration (react-doc-db-migration,
                                       frontend:w5k6yqs13fx), frozen as they were copied
dmt/example/build.py
  real_enrich        what db-migration.project-real adds to them, as one patch (TABLE_PATCH, COLUMN_PATCH,
                     MAPPING_TABLE_PATCH, MAPPING_COLUMN_PATCH, PLAN_PATCH): what the real type adds, in one place
  seed_rows          the rows of the source and the users and masters the target has already
  example_sanitize   the names of the illustration's systems replaced by neutral ones
  example_create     the project, its doc page and schema through react-doc, the databases, the connections,
                     a pool, the tables of each read by a scan, a canvas of a person; every resource marked isExample
```

| | |
| --- | --- |
| the schema | an object of `db-migration.project-real` with the 79 items of `/example`, enriched; the project reads the category `example` |
| Example source | a local database made from the `legacy` tables of the schema: 6 users (`CORP\…`), 10 areas, their N:N, 20 masters, N members, N properties, 2N rooms |
| Example target | made from the `cloud` tables: 5 of the 6 users (UPNs, other ids) and an admin, 10 of the 20 masters (other ids) |
| connections | to each database one of its API system: local ones, or with `--webapi` the mock Web API (45201 and 45202: `dmt local serve local-db/source --port 45201`), since a database speaks one API system for good |
| Example accounts | a [pool](dmt_impl_connection.md#connection-pools) of four connections to the target, as four accounts would be: bound to an execution, they are seen working side by side |
| scans | *Scan: every table* and the global option sets of each database, so a plan can be derived at once |
| Example canvas | a canvas made by hand on the source: the member table and the property table; the main canvas of the source |

**An example names no real system, and says it is an example.** The illustration it starts from names the two systems it was drawn for; `example_sanitize` replaces them wherever they stand as words of their own, in every key, path and text of the items (`Legacy` / `legacy` for the source, `Cloud` / `cloud` for the target), and the resources are named `Example …`. Every resource the example makes carries `isExample: true`, which the graph passes on and the app shows as a mark. Their ids are the tool's, like any other.

The rows meant to fail, so the reports have something to show: a property with no name (the target requires one) and its two rooms; members whose town is longer than the target holds (`check-length`); the N:N rows of the user Cloud lacks (no counterpart in the id map). Everything else verifies.
