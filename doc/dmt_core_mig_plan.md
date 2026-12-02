<!-- The migration plan: what should happen between a source and a target database, and how, as one document kept in versions (it took the place of the migration schema and of the plan derived from it). Its two database parameters, its tables of its own, its table maps, its option set mappings, its steps by hand and options; what it compiles to (operator nodes, actions with dependencies), computed whenever it is read; frozen by an execution. Parent document: dmt_core.md; what every plan shares: dmt_core_plan.md -->

# Migration Plan

A **migration plan** (移行計画, `/mig-plan/{id}`) says **what should happen between a source and a target database, and how**: the tables it migrates from and into, a **table map** for each table of the source (the table of the target it is written into, how a record is found there, how every column is processed), the **option set mappings** its columns go through, the **steps a person does** before or after, its options; and **what it compiles to**: the operator nodes records go through and the actions an execution runs, with their dependencies. It is **one document kept in versions**, built as every plan of the tool is ([dmt_core_plan.md](dmt_core_plan.md)), and nothing of it reads or writes a database: an execution of it does ([dmt_core_mig_exec.md](dmt_core_mig_exec.md)).

```text
database legacy ┄┄ source ┐   two parameters, rebound at any time; their tables of concern through scopes
database cloud  ┄┄ target ┤
                          ▼     a table read there, copied once ┄┄▶ a table of the plan's own (in versions)
mig-plan ──────── one document in versions:
     ┆              its tables (each assumed to be in source or target; one the target lacks planned all the same)
     ┆              table maps: a source table (a version) → a target table (a version), how a row is found,
     ┆                columns: copy | choice | const | skip | undecided, each expecting what it names
     ┆              option set mappings: value → value · steps by hand · options
     ┆  computed whenever it is read: what is not found as expected (what needs it left out), problems,
     ┆  what it compiles to: operator nodes · actions with dependencies · groups
     ┆  frozen into a resource of its own by an execution (says which version it came from, follows none of it)
     ▼
mig-exec ──────── the plan as frozen, run in batches of ranges of ids; per record an outcome; its runs journaled
     │  over (its item)  ·  at any moment (written as a file)
     ▼
mig-report ────── counts by table, every action, the runs, their log, every error met
     ┆  a file of its own: the report, the plan as frozen and the execution as it was, as asked
     ▼
a report read again (External or imported): read only, says where it came from, follows none of it
```

## One document, not a schema and a plan

The migration was once two resources: a **migration schema** (what should happen: frozen readings of both databases, the table maps, the option set maps) and a **migration plan derived from it** (how: operator nodes and actions), each kept in versions of its own, the plan *derived again* whenever the schema changed. They are one resource now, the way the migration check plan already was:

| before | now | why |
| --- | --- | --- |
| a schema written, a plan derived from it and kept | the plan written; what it compiles to **computed whenever it is read**, never kept | what a machine computes from what a person wrote is a function, not a resource: kept, it goes stale and asks to be derived again, and two histories have to be kept in step |
| a plan version frozen so an execution runs what it was made from | **the execution freezes the plan** into a resource of its own, and the version it came from is kept as it was | what must not change is what an execution ran: freezing belongs to the execution ([Frozen by an execution](dmt_core_plan.md#frozen-by-an-execution)) |
| frozen readings of both sides (`{id}.frozen.source`, a reading at a version, *Freeze again*) | **tables of the plan's own**, copied in once, kept in versions, held against their database as read ([The tables of a plan](dmt_core_plan.md#the-tables-of-a-plan)) | a plan depends on what it names by name, and tolerates what is not found; a table the target does not have yet is planned all the same |
| a schema item per map, per option set map, versioned each | the maps and mappings **in the document**; its changes not saved beside it | one document is exported, imported, saved and checked out whole |
| a check plan given a schema to take rules from | a check plan given **a migration plan** (`mig-plan` parameter) | one resource says what the migration writes, and what the check expects |

## Its document

One item of the workspace object (kind `mig-plan`, JSON), its changes not saved beside it (`{id}.draft`, kind `mig-plan-draft`), its scopes beside its versions (`{id}.scope.{s}`); in the partition of what it names ([dmt_core.md](dmt_core.md#where-it-is-kept)). Whatever it migrates is in it: exported as a file ([dmt_impl_file.md](dmt_impl_file.md)), it is a plan on its own.

```yaml
# {id}: kind mig-plan, format dmt.mig-plan/1
name: Legacy to Cloud
description: ''
paramList:                         # its two databases (dmt_core_plan.md#parameters)
  - { id: source, type: database, database: ho93…, tableScope?, choiceScope? }
  - { id: target, type: database, database: ho94… }
tableList: […]                     # its own tables (dmt_core_plan.md#the-tables-of-a-plan), each assumed to be in source or target
choiceList: […]                    # the option sets their columns use, copied with them
tableMapList:                      # in the order a person keeps them (#table-maps)
  - { id: new_memberbasic, source: { table: t1, version: 1 }, target: { table: t2, version: 2 }, match: guid, write: create,
      columnList: […], expect: { source: { table, column }, target: … } }
choiceMapList: […]                 # its option set mappings (#option-set-mappings)
manualList:                        # steps done by hand (#options-and-steps-by-hand)
  - { id: plugins-off, label: Switch off the plugins of the target, text, place: before }
option: { rangeCount: 16, pageSize: 500, maxConcurrency: 4, retryMax: 3, abnormal: { failRate, conflictRate, minCount }, stateSeparate: true, bypassPlugin: false }
```

It is changed, saved into its version or as a new one, discarded, checked out: [A document in versions](dmt_core_plan.md#a-document-in-versions) (`mig-plan/save`, `/discard`, `/version/list`, `/version/checkout`).

## Its two databases

**Source and target are what the plan says of its databases**: two parameters, `source` and `target` (`type: database`), each bound to a database instance, **rebound at any time** (`mig-plan/param/set`), or bound to none yet. A database is migrated from by one plan and into by another, or both by one (a migration inside one database). Each names the scopes its tables and option sets of concern come from ([dmt_core_scope.md](dmt_core_scope.md#of-concern)): what a form offers, what a plan made without a list maps. What works each side when the plan runs is not the plan's: an execution is bound to accounts run by run ([dmt_core_mig_exec.md](dmt_core_mig_exec.md#accounts-bound-run-by-run)).

## Its tables

**What a table map reads and writes are tables of the plan's own** ([dmt_core_plan.md](dmt_core_plan.md#the-tables-of-a-plan)): copied in once (from a database as read, another table of the plan, a file, or written new), assumed to be in `source` or `target`, kept in versions, held against their database as read. So:

- a table map is written before the target has its table (a copy of the source table assumed to be in the target, renamed for it): said *not in its database yet* (`table-not-read`), planned all the same; the execution makes nothing of a table, it writes the records;
- a database read again changes nothing until a person takes it: a table there with other columns is said (`table-differs`), and copied again as a new version its maps are moved to (`mig-plan/table/version/add { isRead, isMoved }`);
- the tables a lookup refers to are found by their logical names among the tables of their side.

`mig-plan/table/list` answers each table with where it is assumed to be, its versions, the maps reading it and what it is against its database as read; `mig-plan/table/list { param }` what is offered of a side.

## Table maps

One per table of the source migrated (`dmt/mig/mig_map.py`), in the order a person keeps them (`mig-plan/update { patch: { mapIdList } }`):

```yaml
id: new_memberbasic                 # its key: the logical name of its source table, unique in the plan
source: { table: t1, version: 1 }   # a table of the plan, a version of it
target: { table: t2, version: 2 }   # absent: not decided yet
isSkipped: false                    # the whole table not migrated (移管対象外); reason says why
match: guid                         # how a record is found in the target: guid | key | pair
matchColumnList: []                 # its key (match: key): [{ source, target, stepList? }]
write: create                       # guid: create; key: none (only found) | create; pair: associate
columnList:                         # an entry per column of the source decided, and per target column fed by none
  - { source: new_name, target: new_name, process: copy }
  - { source: new_phone, target: new_phone, process: copy, stepList: [{ op: digits }] }
  - { source: new_contactmethod, target: new_preferredcontact, process: choice, choiceMap: contact-method }
  - { source: new_layout, target: new_layout, process: choice, choiceMapInline: { optionList: [{ source: 1, target: 100 }], onMissing: fail } }
  - { source: new_importsequence, process: skip, reason: not used in the target }
  - { target: new_origin, process: const, value: legacy }
  - { source: new_webjoin, process: undecided }
expect: { source: { table: { logical, name }, column: { new_name: { name, type } } }, target: … }   # written by the plan
```

| `process` | the column | when it runs |
| --- | --- | --- |
| `copy` | its value goes to `target`, through `stepList` ([Operators](#operators)) when there is one; a lookup goes through the map of the table it refers to | written |
| `choice` | through an option set mapping: one of the plan (`choiceMap`, its key) or its own (`choiceMapInline`): a local option set usually has its own | written |
| `const` | the target gets `value` (with no `source`: a target column fed by none) | written |
| `skip` | not migrated (移管対象外); `reason` says why | left out, listed |
| `undecided` | nobody decided yet (a column of the source no entry names is undecided too) | left out, a warning |

- **How a record is found** decides what a write does, always under [the rule of a record](dmt_core_mig_exec.md#a-record) (never overwrite): `guid` creates the record with the id of the source (one already there is compared); `key` finds records by `matchColumnList` (users by their sign-in name) and creates nothing unless `write: create`; `pair` is an intersect table of an N:N relationship, written as associations.
- **A map names its tables by the plan's tables and its columns by their logical names, and expects what it names** ([Dependencies](dmt_core_plan.md#dependencies)): moved to another table or version, or a column gone, it is an abnormality of the plan, never an error. Its effect for a map: `action` leaves **the table map** out (its table gone, a version it lacks), `rule` leaves **the column entry** out (its column gone), the rest compiled.
- **Proposed from the names** (`mig-plan/map/add { isProposed }`, `mig-plan/map/propose`; `map_propose`): for each column of the source, `copy` to the column of the same name and type of the target, `choice` through a mapping for an option set column (one of the plan for a global option set, made once and named by every column using it; one of its own for a local one, options paired by value, then by label), `skip` for the columns the platform writes itself (`createdby`, `modifiedon`, `versionnumber` …, with the reason), `undecided` for the rest; `match: pair` for an intersect table, `key` for `systemuser`. A person then decides what the names could not.
- **A column no row answers is not migrated, and today breaks its table map** (a party list: `to`, `cc`, `bcc` of an email, its parties rows of `activityparty`; a column not valid for read: [The active reading](dmt_core_database.md#the-active-reading)). `map_propose` proposes it as `copy` like any other column of the same name and type, and the migration reads the source through a `$select` of what it copies (`readColumnList` of `mig_compile.py`), which Dataverse refuses whole: every page of that table fails. Until the migration asks `column_unreadable_reason` as the migration check does ([Columns no row answers](chk_impl_action.md#columns-no-row-answers)), such a column is set to `skip` by hand. The parties themselves are not migrated: `activityparty` is one of the special tables left for later ([dmt_impl_TODO.md](dmt_impl_TODO.md#core-model)).
- `mig-plan/map/get` answers one map as its form reads it: as written, resolved, its problems, what it expects, its two tables with their option sets. `mig-plan/get` answers each map with its state: `ready`, `skipped`, `undecided` (no target yet) or `left-out` (`leftOutWhy`), whether it runs, how many columns of each process, the columns left out.

## Option set mappings

An option set of the source written as one of the target, value to value ([Option set mappings](dmt_core_plan.md#option-set-mappings)): `{ key, name, source: { param: source, choice }, target: { param: target, choice }, optionList, onMissing }`. A global option set is usually mapped once here, and every column using it names the mapping; a local one by the column itself (`choiceMapInline`). A column of `process: choice` naming no mapping is a problem; a mapping a column uses is not removed (`mig-plan/choice/set`, `/choice/propose`, `/choice/remove`).

## Options and steps by hand

`option`: `{ rangeCount, pageSize, maxConcurrency, retryMax, abnormal: { failRate: 0.05, conflictRate: 0.5, minCount: 50 }, stateSeparate: true, bypassPlugin: false }`: defaults from the config ([dmt_core_config.md](dmt_core_config.md#the-keys)), kept by the plan once a person changes one (`optionSaid` says which). `manualList`: **steps a person does** (switching off the plugins of the target, telling the users), placed `before` or `after` the migration; each is a `manual` action the actions after it wait for until it is said done ([dmt_core_mig_exec.md](dmt_core_mig_exec.md)). Both are changed in one form (`mig-plan/update { patch: { option, manualList } }`), and what runs is computed again at once.

## How it runs

**What the plan compiles to is computed whenever it is read, never kept** (`dmt/mig/mig_compile.py`; `compiled` of `mig-plan/get`): its table maps, resolved against the tables of the plan, compiled into **operator nodes** (what records go through) and **actions** (the units of work an execution runs, each depending on others). What depends on nothing left undone may run, so **the dependencies decide what runs side by side**. An execution freezes it as it is.

```text
group: preflight           preflight-connection ×2   preflight-account ×2   preflight-table ×2   preflight-target ×N
          │
group: idmap               idmap-build systemuser          (a table found by key, before what looks it up)
          │
group: migrate new_area    batch ×16  ▦▦▦▦▦▦▦▦▦▦▦▦▦▦▦▦    one action per range of ids: read → convert → write
          │
group: migrate new_member  batch ×16  ▦▦▦▦▦▦▦▦▦▦▦▦▦▦▦▦    after the tables it looks up
          │
group: fixup new_member    batch ×16  ▦▦▦▦▦▦▦▦▦▦▦▦▦▦▦▦    status, lookups closing a cycle: by update
          │
group: post                count-compare per table          (Counts after)
```

**The preflight is not the migration check.** The actions before the records (*Preflight*, 事前確認) say what is true of the databases before anything is written; the counts after them (*Counts after*, 事後の件数) compare the records read against their outcomes. Whether the rows of the target are the rows of the source, and the same, is asked afterwards by the migration check, a tool of its own ([chk_impl.md](chk_impl.md)); no action of a migration plan is called a check.

### Operator nodes

`{ id, kind, label, side?, table?, ... }`, one per thing a record goes through, shared by the actions that use it:

| kind | id | holds |
| --- | --- | --- |
| `read` | `read.{table}` | a table of the source: entity set, primary id, the columns read (the union of what its map reads) |
| `convert` | `convert.{table}` | a table map compiled: per column the target, the type, the steps, an option set mapping inlined, a lookup with how its target id is found (`same-id`, or `idmap` naming its operator), the phase (`main`, or `fixup`: written after) |
| `write` | `write.{table}` | a table of the target: entity set, primary id, the columns written, the columns compared, `create` under [the rule of a record](dmt_core_mig_exec.md#a-record) |
| `idmap` | `idmap.{table}` | a table found by key: the match columns of both sides and their steps |
| `associate` | `associate.{table}` | an intersect table: the N:N relationship of the target, both navigation properties |
| `preflight` | `preflight.{what}.{side}` | a connection answers; every account bound answers and as whom; the tables of the plan are what the database has; how many rows a target table holds already |

### Operators

The steps of a column (`stepList`), applied in order to the value read; a step refusing a value fails the record (it is logged with the reason). **They are the ETL operators, a module of their own that the migration check uses too** ([dmt_impl_etl_ops.md](dmt_impl_etl_ops.md#the-operators): the full list, each with its parameters and an example): of a text (`trim`, `lower`, `upper`, `half-width` 全角→半角, `full-width`, `nfkc`, `digits`, `replace`, `truncate`, `format`, `upn`), of a number or a time (`round`, `date-only`), of any value (`string`, `number`, `integer`, `null-if-empty`, `default`, `const`), refusing a value (`check-length`, `check-required`), and `map`, what an option set mapping becomes, inlined (`optionList`, `onMissing`).

### Actions

```text
{ id, kind, label, group, dependsOn: [action or group ids], operatorList: [operator ids], param,
  isPerRun?, onError: { retryMax, then: pause } }
```

| kind | param | does |
| --- | --- | --- |
| `preflight-connection` | `side` | the first connection of a side answers |
| `preflight-account` | `side` | every account bound to the side answers, as whom; two accounts as one user is a warning. **Done again by every run** (`isPerRun`), since the accounts bound may change between runs |
| `preflight-table` | `side` | the tables and columns the plan names are what the database has (read now): a difference fails it |
| `preflight-target` | `table` | how many rows the target table holds already (records of the same id will be compared, never overwritten) |
| `manual` | `text` | a step a person does and says done: the actions after it wait |
| `idmap-build` | `table` | reads the match columns of every row of the target and of the source: the id map of a table found by key |
| `batch-migrate` | `table`, `range { index, count, lo, hi }` | the records of one range of ids: read → convert → write, a page at a time |
| `batch-associate` | `table`, `range` | the rows of an intersect table, as associations |
| `batch-fixup` | `table`, `range` | the columns of phase `fixup` of the records its batch created, by update |
| `count-compare` | `table` | the records read against their outcomes: every one created, the same, a conflict or failed, none lost |

### Batches

A table is cut into `rangeCount` **ranges of ids** (config `migPlan.rangeCount`, 16 by default), in the order the database keeps ids, so the plan cuts without reading a row; each range is one action (`range_list_fixed` of `dmt/run/id_range.py`; a migration check cuts by the same module, by scanning the ids when it is about to check a table: [Batches](chk_impl.md#batches)). Records of one range are read and written `pageSize` at a time; a page is the unit an action [stops and resumes at](dmt_core_mig_exec.md#pausing-in-the-middle-of-an-action).

### Groups

The actions doing one thing to one table are one **group** (`{ id, kind, label, table?, actionIdList, dependsOn }`): its batches, drawn compact, a cell each (a heatmap of their states). A dependency may name a group: every action of it. Groups are `preflight`, `manual`, `idmap`, `migrate.{table}`, `associate.{table}`, `fixup.{table}`, `post`.

### Dependencies

| an action | waits for |
| --- | --- |
| everything | the `preflight` (and the `manual` actions placed before the migration) |
| a batch of a table | the `idmap-build` of every table found by key it looks up; the `migrate` group of every table it looks up by the same id (a lower rank) |
| a fixup batch | its own batch, and the groups of the tables its deferred lookups refer to |
| an association batch | the `migrate` groups of both tables |
| `count-compare` | the groups of its table |

A lookup closing a cycle, or of a table to itself, does not order the tables: its column is written by the fixup. The rank of a table is one past the highest rank of the tables it looks up.

### When something goes wrong

| what | what happens |
| --- | --- |
| a record a step refuses, the target refuses, whose lookup is not found | the record **fails**: logged with the reason; the action goes on |
| a record found in the target with other values | a **conflict**: logged with every column that differs, never overwritten; the action goes on |
| an action failing as a whole (the network, throttling beyond the retries) | tried again up to `retryMax`; then it fails and the execution **pauses** |
| too many records failing or in conflict (`abnormal: { failRate, conflictRate, minCount }`) | the action stops after its page, the execution pauses saying so: an abnormality is a person's decision |
| a preflight failing | the execution pauses before anything is written |

## Problems

What the plan says wrongly itself is an **error** and keeps it from running (`isRunnable`, `runnableWhy`): a column of a process that writes naming no target column, a column of `process: choice` naming no mapping (or one the plan lacks), a table found by key naming no match column, a step of wrong parameters, a lookup naming no table it refers to or one that is neither a table of the plan nor of the target as read, an N:N map onto no intersect table. **Warnings** say what is left out or guessed (a map with no target table yet: not migrated; a column `undecided`; a value of another type or a longer text than the target holds; a required target column fed by nothing; a target column that can be neither created nor updated; a lookup to a table not migrated: its records must exist in the target with the same ids); **notes** what is only described, not executed. What is not found as expected is said apart, under *What it depends on* ([Dependencies](dmt_core_plan.md#dependencies)). Each problem names where it is (`{ level, where, message }`), and the rest of the plan is still resolved and drawn.

## Explained by diagrams

A plan holds no illustration. Diagrams explaining it are resources of their own, attached to it ([dmt_core_diagram.md](dmt_core_diagram.md)).

## In the app

**The page of a plan has two modes** (*How the migration plan is shown*, remembered as `mig-plan.mode`), its head always in sight: its name, its state (*ready to run*, *not runnable yet*, *n errors*), **the version bar** (the version read, *changes not saved*, *Save*, *Save as a new version…*, *Discard*, the versions: `PlanVersionBar`, shared with the migration check plan), *Add table maps…*, *Execute…*, and *Options and steps by hand…*, *Remove…*:

- **Overview: the plan on one canvas** (`view/MigPlanCanvas.jsx`, `graph/mig-plan-board.js`), filling the page: a **block board** of its source and target (each with the tables of the plan assumed to be in it, their states), its table maps between them (each with its state and what is left to decide), its option set mappings, how it runs (its groups), its steps by hand, what it depends on, the executions made of it; two views (*What reads what*: a line from a source table to the maps reading it and from a map to the table it writes; the blocks alone). **Under it, mounted**, the scenes of its table maps (`/plan/maps`, `graph/mig-map-scenes.js`: both sides drawn by the migration model of cloud-dev-vis, a line per map, a pair of tables with a line per column, a column through its steps, the option set mappings value to value) and of how it runs (`/plan/run`, `graph/mig-plan-scenes.js`: the groups by their dependencies, each batch group a heatmap, a group opening on its actions, an action on its chain of operator nodes). **What is edited is edited where it is drawn**: a click on a table, a map, a mapping, a step opens its form; what makes something is a dashed row of its block, and a command of the bar.
- **Details: the plan as sections**: its two databases (each side a card: the database bound, what was read of it, its tables of concern, *Bind…*), its table maps (a tight list: source → target, its state, how many columns of each process; a row opens the map), its tables, its option set mappings, how it runs, its steps by hand, its scopes, what it depends on (`CheckPlanDepend.jsx`, shared), its problems, the executions made from it.
- **Every view of its tables is narrowed by a table scope of each side** ([dmt_core_scope.md](dmt_core_scope.md#narrowing-a-view): the chips *Source* and *Target* in the bar of the viewport, remembered as the view `mig-plan:{id}:source` / `:target`, the same in both modes): the board keeps the tables of the scopes and the maps between them (`migPlanBoardScoped`), the maps scenes the tables of the scopes (a map whose other table is outside is said on the card of its table, *→ cr_room: outside the scope*: `migMapScoped`), how it runs the tables kept with their groups and actions (a group waited for and outside the scopes stands as a card saying so, *outside the scope: waited for*; the actions of no table always: `migPlanScoped`).
- **Made through a questionnaire, one question a step** (`StepDialog`, *New migration plan*): what kind of plan (*Of two databases, its maps proposed*, or *An empty plan*), between which databases, which tables of the source (those found by name in the target, or chosen one by one), then what will be made. Table maps are added the same way (*Add table maps*); a map opens in a large dialog (its settings, its columns, a column's process chosen in a dialog of its own); a table, an option set mapping, a parameter likewise.
- **A version read whole, or the plan an execution froze, or the plan a report file holds** is shown read only in either mode (`MigPlanRead`).
- **The plans stand in the order a person drags them into** on the page *Migration plans* (an icon between two others, or a row by its handle), those of each data folder among themselves: the rank of each, kept in its draft beside its versions, so it makes no version and no change not saved (`mig-plan/move`; [The order of a list](dmt_core.md#the-order-of-a-list)). The executions of a plan stand by when they were made, its table maps in the order its document keeps them.

## The apis

| | |
| --- | --- |
| plans | `mig-plan/list`, `/get { id, version? }`, `/create { source?, target?, name?, description?, tableList?, paramList?, isProposed? }`, `/update { id, patch: { name?, description?, note?, option?, manualList?, mapIdList? } }`, `/move { id, before?, after? }` (its place among the plans), `/remove` |
| versions | `mig-plan/save { id, isNewVersion?, note? }`, `/discard`, `/version/list`, `/version/checkout { id, version, isDiscarded? }` |
| its databases | `mig-plan/param/set { id, param: { id, database?, tableScope?, choiceScope? } }` |
| its tables | `mig-plan/table/list { id, param? }`, `/table/get`, `/table/add { id, param, copyFrom?, logical?, name?, note? }`, `/table/set`, `/table/column/set`, `/table/column/remove`, `/table/version/add`, `/table/use { id, table, version, mapList?, side? }`, `/table/remove`; `mig-plan/choice/copy` |
| table maps | `mig-plan/map/add { id, add: { tableList \| pairList \| map, isProposed? } }`, `/map/get { id, map }`, `/map/set { id, map, data }`, `/map/column/set { id, map, entry, index? }`, `/map/propose`, `/map/remove` |
| option set mappings | `mig-plan/choice/propose { id, source, target }`, `/choice/set { id, data, key? }`, `/choice/remove { id, key }` |
| dependencies | `mig-plan/localize`, `/depend/rebind`, `/depend/accept { id, map?, table? }`, `/depend/drop` ([Dependencies](dmt_core_plan.md#dependencies)) |
| scopes | `scope/*` with the plan as holder ([dmt_core_scope.md](dmt_core_scope.md#the-apis)) |

Implementation: `backend/dmt/mig/mig_plan.py` (the document, `MapResolver`), `mig_map.py` (a table map), `mig_compile.py` (what it compiles to), over `dmt/plan/`. From the command line ([dmt_impl_cli.md](dmt_impl_cli.md)): `dmt mig-plan list | create | show | add | save | discard | versions | checkout | tables | option | remove`.

## Names

The names of the migration and of the migration check are kept apart everywhere (the app, the documents, the code, the kinds):

| English | 日本語 | kind | never |
| --- | --- | --- | --- |
| Migration plan | 移行計画 | `mig-plan` | *migration schema* (merged into it), *plan derived* |
| Migration execution | 移行実行 | `mig-exec` | |
| Migration execution report | 移行実行レポート | `mig-report` | |
| Preflight (before the records), Counts after | 事前確認, 事後の件数 | actions `preflight-*`, `count-compare` | *check*, *checks before/after* |
| Migration check plan | 移行検証計画 | `check-plan` | *check plan* alone in a title, *data check* |
| Migration check execution | 移行検証実行 | `check-exec` | *check execution* alone in a title |
| Migration check execution report | 移行検証実行レポート | `check-report` | *check report* alone in a title |
