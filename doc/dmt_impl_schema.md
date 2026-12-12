<!-- How the readings of a database are kept and read: items of the workspace object, scans, canvases, what is known. What they are: dmt_core_database.md. Parent document: dmt_impl.md -->

# Readings: Implementation

What a reading of a database is, and the scans, canvases and versions a person sees: [dmt_core_database.md](dmt_core_database.md). This document is how they are kept.

## The object of a database

**Every reading of a database is an item of the workspace object** ([dmt_impl_project.md](dmt_impl_project.md#the-workspace-object)), in the partition of its database, under the key of the database: `{db}.table-list`, `{db}.choice-list`, `{db}.option-set-list` (read, no longer made), `{db}.canvas.{id}`, with the paths `/database/{db}/…`. `DatabaseObject(project, db)` (`dmt/schema/database_object.py`; in Rust, what a database answers of them so far: the summaries the entry keeps, `rust-core/src/resource.rs`) is the readings of one database: its methods take keys without the database (`table-list`, `canvas.{id}`) and add it, so the scans, the canvases, the Excel export and the ER diagram (`dmt/plugins/`) work alike whatever the store is.

What a list of readings needs without opening them (the time and count of each name list, every canvas with its name, origin, action, time, counts, version count) is kept in the metadata of the entry of the workspace object, per database (`databaseById[db]`), rewritten in place with every write: a canvas of a whole database is tens of megabytes a version. An entry written before may still hold `canvasMain` (the main canvas of a page that had one): it is read by nothing.

| method | |
| --- | --- |
| `name_list_get`, `name_list_write`, `name_list_summary` | the head of a name list, a new version, its summary |
| `canvas_doc`, `canvas_create`, `_canvas_write`, `canvas_table_add`, `…_remove`, `canvas_save`, `canvas_refresh`, `canvas_duplicate` | a canvas: read, made, written (a new version), changed |
| `item_version_list`, `item_detail`, `item_data_of(key, version)` | the versions of a reading; one as the asset layer keeps it; the data of one version, parsed |
| `item_head_set`, `item_version_remove` | the head moved; a version removed (never the head, never the only one); the summary of the entry brought in step |
| `scan_run(action, progress, param)` | a scan: the names first, then what it reads; one at a time per database (`scan_progress_get`) |
| `reading_active()` | [the active reading](dmt_core_database.md#the-active-reading): every canvas joined at its head, each table as read last, the option sets of the head of the option-set scan too, with the item and version each came from: what `database/table/get` and a local database of a rehearsal read, and every plan: what it offers of a database parameter, a table copied into it, its tables held against their database as read ([dmt_core_plan.md](dmt_core_plan.md#the-tables-of-a-plan)) |
| `canvas_view(id, …, version, table_scope, choice_scope)` | a canvas with what it draws: its tables and option sets as items of the shape of cloud-dev-vis (`schema-table`, `schema-choice`, built by `dmt/schema/schema_item.py`), of its head or a version (`item_data_of`), narrowed by scopes of the database (`reading_scoped`, `dmt/scope/scope_set.py`) |

A plugin adds a scan of a list (`register_list_scan`: its action, its reader, under the same lock, versions and table of actions) or a kind it only reads (`register_list_kind`). The neutral form of a reading, and its comparison (`schema_diff`: what a canvas keeps as its changes), are `dmt/schema/snapshot_format.py` and `schema_check.py`; a table of a plan held against its database as read is compared by `table_difference` of `dmt/plan/plan_table.py`.

## Canvases

`canvas/get { database, id, version?, tableScope?, choiceScope? }` answers `{ canvas, database, itemList, tableList, externalList, diagram, changeList, versionList, reading, concern?, problemList }`: the items the views of cloud-dev-vis draw (a lookup names the item of its table when the canvas holds it, else the table by its names; the two id columns of an intersect table are drawn as lookups of the tables its N:N relationship joins, from `relationshipManyToManyList`, marked `isManyToMany`; a table says `isCustom` and `isIntersect`, and the N:N relationships it is the first table of, `manyToManyList`; an option set read with its columns says where it is used, `usageList`), the tables with when each was read and whether a migration plan of the workspace holds it (`isInPlan`; `isPlanBound`: some plan holds a table of the database), the tables looked up and not on it. Read at a version (`reading`: which, whether it is the head, when it was read) or narrowed by a scope of the database (`concern`: how many of how many it kept; `problemList`), it holds that reading alone: a table scope alone keeps the option sets the tables it keeps use, not every one a scan of the whole database read. A canvas of a person is drawn as saved: its tables made again from what it holds whenever it is opened (cloud-dev-vis `migrationCanvasSync`), each card where it stood, so the backend reads a canvas again without knowing how it is drawn.

## The apis

`database/table/list { id }`, `database/table/get { id, table, isLive? }`, `database/choice/list`, `database/choice/get { id, name }`, `database/action/list | run | progress`, `database/item/get`, `database/item/version/list`, `database/item/head/set`, `database/item/version/remove`, `canvas/list { database? }`, `canvas/get { version?, tableScope?, choiceScope? }`, `canvas/create { database, name?, tableList? }`, `canvas/update`, `canvas/table/add`, `canvas/table/remove`, `canvas/save`, `canvas/refresh`, `canvas/duplicate`, `canvas/remove`. Those changing what a canvas holds answer what it draws now.
