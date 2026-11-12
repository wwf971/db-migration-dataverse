<!-- Schemas: what a database has, read from it into the object of the database (name lists, scans, canvases); the migration schema (the frontend object) read, checked and written. Parent document: dmt_impl.md -->

# Schemas: Design

Two kinds of schema meet in a plan:

| | what it says | where it is | who writes it |
| --- | --- | --- | --- |
| **the schema of a database** | what the database has: tables, entity sets, columns, their types and lengths, navigation properties, option sets, keys | the data items of [the object of the database](#the-object-of-a-database), a frontend object of the doc page | a driver reading the metadata, when a person asks for it |
| **the migration schema** | what should happen: the tables of both sides as the migration sees them, how tables, columns and option sets map, how a row is found in the target | a frontend object of the doc page | a person in the doc page, the tool through react-doc |

## The schema of a database

Every driver answers the metadata of a database in one **neutral form** (`dmt/schema/snapshot_format.py`), speaking Dataverse's words without the shape of any of its apis:

```text
{ format: dmt.schema/1,
  tableList: [{ logical, name, entitySet, primaryId, primaryName, isIntersect, isCustom,
                columnList: [{ logical, name, type (AttributeType), isRequired, maxLength?, isValidForCreate,
                               isValidForUpdate, targetList?, navigation?, navigationByTarget?, choice? }],
                keyList: [{ logical, columnList }] }],
  relationshipManyToManyList: [{ schema, intersect, table1, column1, navigation1, table2, column2, navigation2 }],
  choiceList: [{ name, displayName?, isGlobal, optionList: [{ value, label }] }] }
```

## The object of a database

**Nothing is read from a database by looking at it.** Reading is an action a person runs, each reading is kept with the time it was made, and what is kept is what the database *was*: it may have drifted since. So whatever reads for a canvas reads the database, never another reading, and a table whose name a list still holds may be gone when it is read (it is then refused, saying so).

Everything read from one database is the data of **one frontend object** of the doc page of the project (react-doc `main/doc_page_impl_obj_frontend.md`), of the type `db-migration.database` ([The package](dmt_impl_doc_page.md#the-package)), made by the first reading and named in the database (`object: frontend:{id}`). Its data items, all in its partition `main`, all json:

| kind | key | what it holds | versions |
| --- | --- | --- | --- |
| `table-list` | `table-list` | the names of every table, without columns: `{ time, source, itemList: [{ logical, name, entitySet, primaryId, isIntersect, isCustom }], change }` | every reading is a new version, the head the one searched; `change { added, removed }` since the one before |
| `choice-list` | `choice-list` | option sets with their options: `itemList: [{ name, displayName, isGlobal, optionList, isBoolean?, usageList? }]`, and `scan { scope, columns }`, the parameters of the scan that made it | likewise; each version's note ends with its parameters (`-global-nocols`, `-all-cols` …), by which versions are told apart |
| `option-set-list` | `option-set-list` | the complete option-set scan of earlier versions of the tool: no longer made, still read (the Excel export) | as saved |
| `canvas` | `canvas.{id}` | [a canvas](#canvases) | every reading and every saved drawing |

The entry of the object holds, in its metadata, what a list of them needs without opening them (`canvasById`: name, origin, action, time, counts; `canvasMain`; the time and count of each name list). The tool writes these files itself ([Objects the tool writes itself](dmt_impl_doc_page.md#objects-the-tool-writes-itself)): `dmt/schema/database_object.py` (`DatabaseObject`) over `dmt/schema/frontend_object_write.py`.

**The versions of a data item are kept, and a person chooses among them** as the asset panel of a doc page lets one, by the rules of the asset layer (`versionCheckout`, `versionDelete` of react-doc's asset store, done here on the same files): `database/item/get { id, key, version? }` answers the item as the asset layer keeps it (its record, its item file, its versions, its events, the start of the data of one version), `database/item/version/list { id, key }` its versions alone, the head first in time order; `database/item/head/set { id, key, version }` moves the head to one of them, which is then what is searched, drawn and planned against, and what a later reading is made from; `database/item/version/remove` removes one for good, never the head and never the only one, the versions made from it naming what it was made from. The entry of the object is brought in step with the new head. In the app: the clock button of every row of *Scans and canvases*, and *Versions…* of a canvas, open the data item (what it is and where it lies, its versions, the data of the version chosen, what happened to it).

### Scans

A **scan** is an action of a database that reads from it and keeps what it read. The scans and what they make are named alike (`scan-…`, *Scan: …*); a scan of tables makes **its** canvas, one per action, and run again it makes a new version of that canvas:

| action | reads | makes |
| --- | --- | --- |
| `scan-table-list` | the names of every table (one request) | a version of `table-list` |
| `scan-choice-list` (*Scan: option sets*) | parameters `scope` (`global` by default, or `all`: the local sets of every table too, including Boolean, state, status and multiselect fields) and `columns` (`false` by default; `true`: the table columns using each set). The defaults are one request; any other combination reads the option-set columns of every table | a version of `choice-list` |
| `scan-all` | every table with its columns, local option sets, keys, relationships; every global option set | the canvas *Scan: every table* (and both lists) |
| `scan-custom`, `scan-system`, `scan-intersect` | the custom tables; the system's; the intersect tables of the N:N relationships | a canvas each |
| `scan-migration` | the tables the migration schema names for this database and those they look up | the canvas a plan needs |

Every scan of tables lists the names first (it needs them to know which tables to read), so the list is never older than a canvas. `database/action/list` answers the scans with what each made last, `database/action/run { id, action, param? }` runs one (`param`: the parameters of the option-set scan; the action lists its combinations in `paramChoiceList`, the default first; the app runs the default from the scan's button and the others from the menu beside it); in the app a scan is a [message](dmt_impl_message.md#actions) sent to the database (`database.scan`), so its result stays under the activity of the database. A scan of many tables takes minutes on a real database: `database/action/progress` says where one is (`{ action, done, total, table }`), and one database runs one scan at a time.

`register_list_scan` lets a built-in plugin register a list reader and product kind, reusing the same scan lock, version writer, item history and action table; `register_list_kind` a kind it reads with no scan of its own. The Excel export reads one saved version of `choice-list` (or of the earlier `option-set-list`), never combining canvases or independently dated lists: it reads it offline, or explicitly scans first with the parameters it needs and pins the version just created. Every scan returns its exact version while holding the scan lock. A failed refresh does not fall back to old data. The export itself: [dmt_impl_plugin_option_set_export_excel.md](dmt_impl_plugin_option_set_export_excel.md).

### Canvases

A **canvas** is tables of a database with their columns, the option sets their columns use and the relationships between them, as they were read, and how they are drawn. It is a resource held by its database (`/database/{db}/canvas/{id}`), and of one of two origins:

| origin | made by | changed by | drawn as |
| --- | --- | --- | --- |
| `action` | a scan | running the scan again; never by hand | scenes generated from what it holds ([in the app](dmt_impl_ui.md#canvases)) |
| `user` | a person | adding and taking off tables, placing its cards, adding notes and lines | one diagram, kept as drawn |

```text
{ format: dmt.canvas/1, id, name, description, origin, action?, time, timeCreated, source: { connection, method, url, version },
  schema: { tableList, choiceList, relationshipManyToManyList },   the neutral form: what it holds, as read
  tableTime: { logical: time },                                    when each table was read
  diagram: { nodes, connections } | null,                          a canvas of a person: how it is drawn
  isSystemColumnShown, changeList: [{ time, timeFrom, count, tableAdded, tableRemoved, tableChange, columnChange,
                                      choiceAdded, choiceRemoved, choiceChange }] }
```

- **A table put on a canvas is read then** (`canvas/table/add`): its columns, **every option set its columns use** (local and global, state and status too, each with its options), the relationships naming it. An option set the canvas holds already is replaced by the reading, not kept twice.
- **Reading a canvas again** (`canvas/refresh`) reads its tables from the database: a table that is gone leaves it, one that changed is kept as it is now, and what changed (`schema_diff`: tables, attributes of a table or a column each as `[before, after]`, options added, removed, renamed) goes to the head of `changeList`. A canvas of a scan is read again by running its scan.
- **The drawing of a canvas of a person** is a diagram of the card diagram framework, saved whole (`canvas/save { diagram, tableList }`: a table taken off the drawing leaves the canvas). Its tables are made again from `schema` whenever it is opened (cloud-dev-vis `migrationCanvasSync`), each card where it stood, so the backend reads a canvas again without knowing how it is drawn.
- **One canvas is the main one** of its database (`canvas/main/set`; the first, when none was chosen): the one the page of the database shows.
- `canvas/duplicate` copies any canvas into one of a person, so what a scan made can be arranged by hand.

`canvas/get { database, id }` answers a canvas with what it draws: `itemList` (its tables and option sets as items `{ key, kind, path, data }` of the shape of the migration schema, `schema-table` and `schema-choice`, so the views of cloud-dev-vis draw a canvas and the schema with the same code; a lookup names the item of its table when the canvas holds it, else the table by its names), `tableList` (`{ logical, name, columnCount, timeRead, isInSchema }`), `externalList` (the tables looked up from the canvas and not on it), `diagram`, `changeList`, `versionList`. One function makes a table as read into an item (`table_item_build`), for a canvas and for `schema/import` alike. **Writing a table of a canvas into the migration schema is `schema/import`**: a canvas is where a reader finds what a database has, the schema where what should happen to it is written.

### What is known of a schema

`DatabaseObject.schema_known()` is every canvas of a database joined: **each table as it was read last**, whichever canvas read it, with the option sets likewise from canvases and registered choice lists (global-only or complete). It is what a plan is derived against ([dmt_impl_plan.md](dmt_impl_plan.md)), what `schema/check` and `schema/import` read, and what `database/table/get` answers for a table already read (a table never read is read from the database then, and kept nowhere). Removing a canvas removes what it alone knew. This combined view is not an Excel export input.

## The migration schema

The migration schema is a **frontend object** of the doc page of the project (react-doc `main/doc_page_impl_obj_frontend.md`), the same thing the doc page `react-doc-db-migration` draws its illustrations from: its data items are the kinds of the package cloud-dev-vis (`doc/power-platform-migration.md`): `system`, `schema-table`, `schema-choice`, `mapping-table`, `mapping-column`, `mapping-choice`, `plan`, `plan-post`, `report-run`, `report-verify`, `layout`. The first folder of a path is the **category** (`/example`, `/real`); a plan reads one (`schema.category` of the project).

### Reading the object

The tool reads the object from its folder as react-doc keeps it, with react-doc not running (`dmt/schema/frontend_object.py`): `object.yaml`, the entry (name, type), every `item-list.yaml` (the records `{ key, kind, itemId, name, pathList }`, the first record of a key or an item kept), and the head of each item (`item.yaml` `versionIdHead`, `{versionId}.{fileExt}`). The model is built as cloud-dev-vis builds it (`dmt/schema/migration_model.py` mirrors `migrationModelBuild`), with the same checks (a lookup naming a table not found, a mapping naming an item not found), so the tool and the scenes of the doc page see the same thing. An item missing or deleted is a problem of the model, not a crash.

### What the real type adds

`db-migration.project-real` (declared by the react-doc package of the tool, [dmt_impl_doc_page.md](dmt_impl_doc_page.md#the-package)) started as a copy of `db-migration.project`: the same partitions, the same modes, the components of cloud-dev-vis. What it adds is **in the data, as optional keys**, so every view draws an object of either type; the illustration's type is left behind on purpose.

| kind | key | means |
| --- | --- | --- |
| `schema-table` | `entitySet`, `primaryId`, `relationship` | where nothing read says it (a local database is made from them) |
| | `isIntersect` | the intersect table of an N:N relationship (two lookups, nothing else to compare) |
| | `keyList: [[column]]` | alternate keys |
| column of a `schema-table` | `maxLength` | the length, so a check and a local database know it (the illustration says it in `description`) |
| `mapping-table` | `write: upsert \| create-missing \| none \| associate` | how its rows are written; by default from `match`: `guid` upserts by the id of the source, `key` writes nothing (the rows are only found: users), `pair` associates |
| | `matchColumnList: [{ source, target, stepList? }]` | for `match: key`: the columns finding a row in the target, the source's through operators (`DOMAIN\user` → its UPN). Required with `match: key` |
| | `isSkipped` | left out of plans |
| `mapping-column` | `stepList` of [operators that do something](dmt_impl_plan.md#operators) | `digits`, `check-length`, `upn`, `trim`, `replace`, `format` …; `text` stays a description, which the plan lists as a note |
| | `value` | the value of a `kind: default` |
| | `onMissing: fail \| null` | a choice or a lookup that finds nothing |
| `plan` | `option: { batchSize, extractPartitionCount, maxConcurrency, … }` | the options of the plans derived from the schema ([Options](dmt_impl_plan.md#options)) |

The visual editor of a column mapping (cloud-dev-vis `MigrationEditData.js`) draws an operator other than `text`, `mapping`, `choice` and `abandon` as a text operator and keeps its step, so a save writes it back with its parameters.

The plan of the illustration's own items, unchanged, is not executable, and says why: a default names no value, a table found by columns names none, and the type is the illustration's.

### Checking it

`schema/check { database }` compares the tables of one database of the migration schema with [what is known of it](#what-is-known-of-a-schema): a table or a column the database does not have (error), a type or a length that differs (warning), an option the option set of the database lacks (error). It is the check the report asked for (the real column names of the illustration are unverified).

## Writing the migration schema

Through react-doc only ([dmt_impl_doc_page.md](dmt_impl_doc_page.md)), so each write is a version of its item, recorded in its item list, in the partition of its category:

- `schema/create { name }`: a new object of the type `db-migration.project-real`, bound to the project;
- `schema/import { database, tableList }`: tables of a database as they were read last written as `schema-table` items (with `entitySet`, `primaryId`, `maxLength`, lookups naming the items of the tables they refer to) and their option sets as `schema-choice` items; an existing item is updated (its keys merged), an unchanged one skipped. So the migration schema starts from what the database really has;
- `schema/copy { fromDocPage, fromObject, fromCategory, toCategory, keyMap }`: the items of a category of another object copied (their paths moved to the new category, keys kept or a prefix replaced).

## The apis

`schema/get`, `schema/object/list`, `schema/bind { object, category }`, `schema/create`, `schema/item/list { kind, isData }` (with `isData`, every item with its data: what the scenes of the schema are drawn from), `schema/item/get { key }`, `schema/check`, `schema/import`, `schema/copy`; of what is read from a database: `database/table/list { id }` (the names as listed last, each with when its columns were read), `database/table/get { id, table, isLive? }`, `database/choice/list`, `database/choice/get { id, name }` (with the columns using it), `database/action/list | run | progress`, `database/item/get`, `database/item/version/list`, `database/item/head/set`, `database/item/version/remove`, `canvas/list { database? }`, `canvas/get`, `canvas/create { database, name?, tableList? }`, `canvas/update`, `canvas/table/add`, `canvas/table/remove`, `canvas/save`, `canvas/refresh`, `canvas/duplicate`, `canvas/main/set`, `canvas/remove`. Those changing what a canvas holds answer what it draws now.
