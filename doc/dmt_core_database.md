<!-- The database instance: what it is, what was read from it (readings), what is done to it (scans, the migration order of its tables, the ER diagram), what it holds beside its readings (scopes). Parent document: dmt_core.md. How it is reached: dmt_core_connection.md and dmt_impl_connection.md -->

# Database

A **database** (`/database/{id}`) is one Dataverse database instance: `{ name, description, kind: dataverse, api, connectionList, note, rank? }`, an item of kind `database` of the workspace object. The databases stand in the order a person drags them into, those of each data folder among themselves (`rank`, written in place by `database/move`, absent until the database is first moved: [The order of a list](dmt_core.md#the-order-of-a-list)). It is **neither a source nor a target**: a migration plan makes it one or the other, by its parameters ([dmt_core_mig_plan.md](dmt_core_mig_plan.md#its-two-databases)). It speaks one API system for good (`api`) and is reached through its connections, the first by default ([dmt_core_connection.md](dmt_core_connection.md)).

## Readings

**Nothing is read from a database by looking at it.** Reading is an action a person runs; each reading is kept with when it was made, and says what the database *was*: it may have drifted since. Every reading of a database is an item of the workspace object, in the partition of the database, under its key:

| kind | key | holds | versions |
| --- | --- | --- | --- |
| `table-list` | `{db}.table-list` | the names of every table, no columns: `{ time, source, itemList: [{ logical, name, entitySet, primaryId, isIntersect, isCustom }], change }` | a version per reading, `change { added, removed }` since the one before |
| `choice-list` | `{db}.choice-list` | option sets with their options: `itemList: [{ name, displayName, isGlobal, optionList, isBoolean?, usageList? }]`, `scan { scope, columns }` | a version per reading, the note ending with its parameters (`-global-nocols`, `-all-cols` …) |
| `canvas` | `{db}.canvas.{id}` | [a canvas](#canvases) | every reading, every saved drawing |

**The versions are kept, and a person chooses among them**, by the rules of react-doc's asset layer: the head is what is searched, drawn and copied by default; it may be moved to an older version, an old version removed for good (never the head). What a later resource takes from a reading says the item and the version it came from, and follows neither: a table copied into a plan ([The tables of a plan](dmt_core_plan.md#the-tables-of-a-plan)), an export.

### The active reading

**What the tool takes a database to be while nothing names a version**: every canvas joined, each at its head, so a table is as it was read last, whichever canvas read it; the option sets likewise, with those of the head of the option-set scan. It is not an item: it follows the heads, so a person changes it by reading again (a scan, a canvas refreshed) or by moving the head of a reading to an older version.

It answers with **where everything came from** (`tableFrom`, `choiceFrom`: the item and the version each table and option set was taken from, and when that was read; `meta`: a hash, the latest time, the counts), so whatever copies from it says what it copied. Its readers: a table asked by name (`database/table/get`), a local database made for a rehearsal, and **every plan** (a migration plan, a migration check plan): what is offered of a database parameter is the plan's own tables over the active reading of its database, a table is copied from it into the plan once, and every table of the plan is held against it each time the plan is resolved ([Parameters](dmt_core_plan.md#parameters), [The tables of a plan](dmt_core_plan.md#the-tables-of-a-plan)).

What a table is, as read, in every reading (the **neutral form**, `dmt/schema/snapshot_format.py`, the words of Dataverse without the shape of any of its apis):

```text
{ format: dmt.schema/1,
  tableList: [{ logical, name, entitySet, primaryId, primaryName, isIntersect, isCustom,
                columnList: [{ logical, name, type, isRequired, maxLength?, isValidForCreate, isValidForUpdate,
                               isValidForRead?, targetList?, navigation?, navigationByTarget?, choice? }],
                keyList: [{ logical, columnList }] }],
  relationshipManyToManyList: [{ schema, intersect, table1, column1, navigation1, table2, column2, navigation2 }],
  choiceList: [{ name, displayName?, isGlobal, optionList: [{ value, label }] }] }
```

**A column no row answers is kept in the reading, and said so**: by `isValidForRead: false` (the attribute metadata's `IsValidForRead`, kept only when false, as readings are large; a reading made before it was kept lacks it, and the database is read again to have it), or by its type (`PartyList`: to, cc, bcc…, its parties rows of `activityparty`; `CalendarRules`: rows of `calendarrule`). The migration plan and the pages still show such a column (a party list is valid for create), but **Dataverse refuses a whole `$select` naming one**, so whatever reads rows asks `column_unreadable_reason` of `snapshot_format.py` first, the one place deciding it. What it means for the data: a column not valid for read is the platform's own, answered by no API, so nothing of it is lost; **a party list is data** (who an activity was with), kept as rows of `activityparty`, and **neither the migration nor the check carries it yet**: the migration check never reads one and does not verify the parties ([Columns no row answers](chk_impl_action.md#columns-no-row-answers)); the migration proposes it as copied and fails on it until it is skipped by hand ([Table maps](dmt_core_mig_plan.md#table-maps)). It is the platform's, not a plan's: a table a plan copied before the database was read again learns it from the active reading each time the plan is resolved, its versions untouched.

## Scans

A **scan** is an action of a database that reads from it and keeps what it read (`database/action/run`, the message `database.scan`). A scan of tables makes **its** canvas, one per scan, read again by running it again:

| scan | reads | makes |
| --- | --- | --- |
| `scan-table-list` | the names of every table (one request) | a version of `table-list` |
| `scan-choice-list` | option sets; `scope` `global` (default) or `all` (the local sets of every table too), `columns` `false` (default) or `true` (the columns using each set) | a version of `choice-list`, and the canvas *Scan: option sets* (every set read a card of its own, with where it is used when the columns were read; read again with the parameters it was read with: `scanParam`) |
| `scan-all` | every table with its columns, local option sets, keys, relationships; every global option set | the canvas *Scan: every table* |
| `scan-custom`, `scan-system`, `scan-intersect` | the custom tables; the system's; the intersect tables of N:N relationships | a canvas each |
| `scan-plan` | the tables the migration plans of the workspace hold of this database (assumed to be in a parameter bound to it, as source or as target), and those their lookups refer to | the canvas *Scan: tables of the migration plans* |

Every scan of tables lists the names first, so the list is never older than a canvas. A scan of many tables takes minutes on a real database: `database/action/progress` says where one is, and one database runs one scan at a time. A list of option sets scanned before such a scan made a canvas is given its canvas when its database is opened or the tree of resources is read (`database/get`, `base_graph`: `choice_canvas_adopt`), from the head of the list, read at the time the list was read: nothing is read from the database.

## Canvases

A **canvas** (`/database/{db}/canvas/{id}`) is tables of a database with their columns, the option sets they use and their relationships, as read, and how they are drawn. Its origin is `action` (a scan made it: read-only, its scenes generated) or `user` (a person adds tables, read from the database then, and places their cards).

```text
{ format: dmt.canvas/1, id, name, description, origin, action?, time, timeCreated, source: { connection, method, url, version },
  schema: { tableList, choiceList, relationshipManyToManyList },  tableTime: { logical: time },
  diagram: { nodes, connections } | null, isSystemColumnShown, changeList: [...] }
```

A table put on a canvas is read then, with every option set its columns use; reading a canvas again keeps what changed (`changeList`). `canvas/duplicate` copies any canvas into one of a person.

**A canvas is read at any of its versions and narrowed by scopes of its database** (`canvas/get { version?, tableScope?, choiceScope? }`): its head unless a version is named, the tables (or option sets) a scope keeps of it alone ([dmt_core_scope.md](dmt_core_scope.md#of-concern)), the option sets drawn then being those the tables kept use. It says which version it read (`reading`) and, narrowed, what the scope kept of it (`concern`) and what it met (`problemList`: a scope that keeps nothing draws nothing, and says why). This is how a scan result is looked at in [the overview of its database](dmt_impl_ui.md#the-overview-of-a-database).

## The migration order of tables

**In which order the tables of a database can be migrated is told from what was read of them**, and nothing else: a row holding a lookup can only be written once the row it refers to exists, so a table comes after every table its columns look up. **Planning it is the plugin *Migration order planning*** (`plugins/mig-order-planning/`, [dmt_core_resource.md](dmt_core_resource.md)): its action `plan` reads nothing from a database; it takes table scan results found by type (those a database holds, at their head or a version, or one loaded from a file; several joined, a table as it was read last, which of the scan results of one database is its active reading), of every table or of those of a table scope ([dmt_core_scope.md](dmt_core_scope.md)), and each order is an item the plugin holds, saying the execution that planned it; the execution names the scan results and the scope it took. The page of a database lists the orders planned from what it holds.

```text
new_area ◀── new_building ◀── new_floor          an arrow: looks up. new_area first, then new_building, then new_floor
   ▲               ▲
   └── new_site ───┘                              new_site waits for both

level 1: new_area      level 2: new_building      level 3: new_floor, new_site
```

| word | what it is |
| --- | --- |
| **edge** | table A looks up table B (a column of A is a lookup to B): B comes first. The table of an N:N relationship looks up the two tables it joins. **A lookup the platform writes itself orders nothing** (who made a row, who changed it, what follows its owner): a migration does not write it, or every table would wait for the users, and the users for themselves |
| **level** | the tables with nothing left to wait for are level 1; a table stands one level past the farthest table it waits for. **The tables of one level are independent of each other**: migrated in any order, or side by side |
| **cycle** | tables that reach each other along lookups (a strongly connected component of several tables): none can come first with every lookup written. They are written in an order given, **without the lookups deferred**, which are written in a second pass once every row of the cycle exists. A lookup that may be empty is deferred rather than one that must be filled |
| **self lookup** | a column looking up rows of its own table (a parent of the same table): it orders nothing between tables, and is deferred the same way |
| **looked up from outside** | a table looked up that is not among those ordered (the users of the platform, a table a scope leaves out): taken to be there already |

```text
{ format: dmt.table-order/1, name, time, source: { name, timeRead, scanList: [{ name, heldBy, item, version? }], heldBy? }, scope: { name, text, groupList?, heldBy, item, … } | null, warningList,
  result: { tableList: [{ logical, name, order, group, level, isSelf, isInCycle, lookupCount, lookedUpCount }],     in the order
            groupList: [{ id, level, tableList, isCycle, isSelf, deferList: [{ table, column, target, isRequired }] }],
            levelList: [{ level, groupList, tableCount }],
            edgeList:  [{ source, target, columnList, isSelf, isInGroup, isDeferred }],
            externalList, count, isOrdered } }
```

`externalList` names, for each table looked up from outside, the tables looking it up (`byList`) and their columns (`columnList`; an order computed before keeps `byList` alone).

The order itself is a pure function of a schema in the neutral form (`table_order_compute`, `plugins/mig-order-planning/python/mig_order_compute.py`: the strongly connected components by Tarjan's algorithm, without recursion, so thousands of tables are no trouble). A plain order of tables (`isOrdered`) is the lucky case of no cycle. The page of a result draws it in scenes: a block per level, a cycle with the lookups between its tables, the deferred ones dashed, the levels as swimlanes, or a matrix of which table looks up which; and writes it as an Excel workbook, both names of every table and column, those views drawn in a sheet of it ([dmt_impl_ui.md](dmt_impl_ui.md#the-migration-order), [dmt_impl_plugin_mig_table_order_excel.md](dmt_impl_plugin_mig_table_order_excel.md)).

**Its scenes are narrowed by a table scope of the database when one is chosen** ([dmt_core_scope.md](dmt_core_scope.md#narrowing-a-view); a chip in the bar of the scenes, on its page and in the overview of the database alike, remembered per order: `order:{database}/{order}`). It is a view of the order computed, not another order: `tableOrderNarrow` of `graph/mig-table-order-scenes.js` keeps the tables of the scope at their levels, **the levels numbered as in the whole** (a level holding none is not drawn: the gap in the numbers says so); **a lookup to or from a table out of the scope is never dropped silently**: the row of the table says how many tables out of the scope it looks up and is looked up by; **a cycle crossing the scope is said whole**: its row says how many of its tables are out of the scope, and its scene draws them as grey cards *outside the scope*, with the lookups between them. A scope keeping none of its tables: the scene says so.

## Scopes

**A database holds scopes**: sets of its tables and sets of its option sets, saying what is of concern, each with groups inside it ([dmt_core_scope.md](dmt_core_scope.md)). A scope is held against what was read of the database (the names listed, the active reading) and keeps what its items find there. A plan given the database (a migration plan, a migration check plan) takes its tables and option sets of concern from one, the migration order above is computed for one, and a scan result is looked at narrowed to one ([Canvases](#canvases)).

## The ER diagram, as a file

**The plugin *ER diagram visualization*** (`plugins/er-diagram-visualization/`; its page: [dmt_impl_plugin_er_diagram_html.md](dmt_impl_plugin_er_diagram_html.md)) draws the ER diagram of **one table scan result** (the one a database holds, at its head or a version, or one loaded from a file) and **one option set scan result** (or none) by its action `draw`, and writes the diagram as **one HTML file** (its special export `page`): the scenes of the flexible switch, the tables and their lookups, a click opening a table or an option set, offline. Nothing is read from the database. The diagram is held by the plugin; the file is written where the person says and never kept.

## The apis

`database/list`, `database/get`, `database/create`, `database/update`, `database/remove`, `database/bind`, `database/connection/add | remove`; of its readings: `database/table/list { id }`, `database/table/get { id, table, isLive? }`, `database/choice/list`, `database/choice/get`, `database/action/list | run | progress`, `database/item/get`, `database/item/version/list`, `database/item/head/set`, `database/item/version/remove`, `canvas/list | get { database, id, version?, tableScope?, choiceScope? } | create | update | table/add | table/remove | save | refresh | duplicate | remove`; (the migration orders planned from what it holds are the plugin's: `plugins/mig-order-planning/`, the one api); of its scopes: `scope/*` with the database as holder ([dmt_core_scope.md](dmt_core_scope.md#the-apis)). Implementation: `backend/dmt/core/resource.py` (the record), `backend/dmt/schema/database_object.py` (the readings), `backend/dmt/schema/mig_table_order.py` (the migration order), `backend/dmt/scope/` (the scopes).
