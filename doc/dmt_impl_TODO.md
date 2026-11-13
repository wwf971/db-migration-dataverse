# What is left for later

Grouped by layer; the design documents point here. When an item is built, remove it (its design belongs in its document); when part of it is, say what is still missing.

## drivers

- **Reading Legacy from SQL Server** (its filtered views): a driver for the API system `sqlserver`, read-only, for when the Web API of Legacy is slow, missing (before 8.0) or Kerberos-only (0-report-xrmtoolbox.md §5.3).
- **The SOAP organization service** for a Legacy older than 8.0 (the API system `sdk-dotnet`), and the **TDS endpoint** of Cloud for reads in SQL (`tds`): both are listed as API systems already, not available.
- **Authentication**: AD FS (an internet-facing Legacy), a certificate instead of a client secret, a sign-in in a browser window without a code to type (the authorization code flow with a loopback redirect). Kerberos (`requests-gssapi`, `requests-negotiate-sspi`).
- **A lookup written empty on update** (`DELETE {set}({id})/{navigation}/$ref`); a lookup of several target tables (Customer, Owner) chosen by the value.
- **`CreateMultiple` / `UpsertMultiple`** where the target has them, beside `$batch`.

## schema

- The data of each kind checked against a schema of its own (react-doc TODO `object-frontend-schema`).
- `schema/import` of the mappings themselves: proposing table and column mappings by logical names.
- A diff of the migration schema against what was read of a database shown in the doc page, not only in the tool.
- **The object of a database in the doc page**: a mode of `db-migration.database` drawing its canvases there (the built-in overview lists its items today); react-doc checking the data of its kinds.
- **Old versions of a large canvas** (the whole schema of a database is tens of megabytes a version) thinned out, keeping their changes; a scan stopped while it runs, and its progress kept in its message.
- A canvas of a person holding a global option set no column of its tables uses; a canvas across two databases.

## plan

- **plan-post**: the audit columns (createdby, modifiedby, modifiedon) restored after the load (impersonation, `MSCRMCallerID`), and master references set after the migration when the master is loaded by another process; today a master found by key is mapped in the load itself.
- A filter of the source rows per table (only active rows, a date range).
- Users mapped by an explicit table (`DOMAIN\user` → UPN where the names differ), not only by an operator.
- Special tables: `activityparty`, `annotation` with its file, `connection`, currencies.

## execution

- **Dead letters tried again**: a new round of the batches holding them, after the source is fixed, without a new execution.
- **Loads streaming behind their extract**, batch by batch, instead of after the whole extract of the table.
- **Pools, further**: a verification worked through a pool too (it reads through the first connection of the target today); which connection did a task, kept with the task and shown on its block; an account that keeps being throttled or refused taken out of the turn while a run goes on; adapting the concurrency to `x-ms-dop-hint` and to 429s; pools from the command line (`dmt call pool/…` today).
- **Plugin steps switched off and on** by the plan (`sdkmessageprocessingstep.statecode`), beside the bypass header.
- Publishing the run and verification reports into the migration schema as its `report-run` and `report-verify` items (they already have their shapes), so the doc page draws the real run.

## sql2fetchxml

- **Running a query**: the FetchXML sent through a connection of a database of the workspace, its rows shown, page after page; the Web API request (`{entity set}?fetchXml=…`) to copy.
- **The other way**: a FetchXML query written as SQL.
- A query inside a condition anywhere in `WHERE` (the link types `any`, `not any` inside a filter); a target version chosen, so a query for an on-premises database is written without the newer features instead of with a note on each.
- Option set labels in conditions (`statuscodename = 'Active'`) looked up in the option sets read from the database; names completed while typing, from what was read of the database.
- A mode of `db-migration.sql2fetchxml` in the doc page, drawing a query with its FetchXML there; an export and import of queries as `.sql` files.
- The words of the problems in the language of the app.
- **One executable shared by the build targets** (a small launcher starting the first with `--target`), if the size of a second executable matters ([One folder, several executables](dmt_impl_build.md#one-folder-several-executables)).

## ui

- More of what is done on a resource as messages ([dmt_impl_message.md](dmt_impl_message.md#actions)): reading a schema, checking the migration schema, deriving a plan; the notices of the app kept as notes; old messages moved out of the log by month.
- The reasons of errors, which the backend words in English, in the language of the app (a code and its values instead of a sentence).
- The plan and an execution as scenes (the order of loading, the phases and steps with their progress), drawn in the app with the card diagram framework as the migration schema is, rather than as tables.
- The scene shown of a canvas in the path of the app, so back and forward go through scenes too, and a link names a table of a canvas.
- A canvas of a person read again while it has unsaved changes keeps them (today the drawing is loaded anew); its lines routed around the cards a new table lands among.
- The window of the app remembered (its size and place), and a second window on another project.
- A diff of two versions of a canvas chosen freely (the changes between neighbours are kept), and of two plans, in the app.
- The app with a python of its own, so a machine needs none.
