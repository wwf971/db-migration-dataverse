<!-- The example data: its types, its instances, how they are kept isolated. Parent document: dmt_impl.md -->

# The Example Data: Design

**Example data is what the tools working on databases (the migration, the migration check) are tried with when no Dataverse is at hand**: databases read, a migration plan made of them with what a person decided (its second version), an execution of it to run, pause, kill and resume, a migration check plan in versions as a person made them, with an execution already run and its report. The tool makes it, beside your own data in the workspace you work in, and takes it away again. SQL to FetchXML has examples of another kind (what a new query starts with: `sql2fetchxml/example/list`), which are not this.

## Types and instances

**There are several types of example**, each a scenario of its own (`EXAMPLE_TYPE_LIST` of `example-data/python/dmt_example/build.py`, a module per type with a `build(b)`). **Everything of the example data lies in one folder of the repository, `example-data/`** ([its README](../example-data/README.md)): its python package `dmt_example` (`example-data/python/`), its Rust version (`example-data/rust-example/`), the tables both read (`example-data/data/`).

| type | module | what it holds |
| --- | --- | --- |
| `small` | `example-data/python/dmt_example/migration_small.py` | seven tables of Legacy and Cloud, about a hundred rows ([below](#the-small-example)) |
| `medium` | `example-data/python/dmt_example/migration_medium.py` | thirty-six tables, about seven thousand rows: the patterns a real database has ([below](#the-medium-example)) |

**A file of a type is named by what the type is for, then the type**: `migration_small.py` and `migration_medium.py` are for the migration and the migration check, `check_input.py` is what an instance adds to the input workspace of Migration check input ([below](#in-the-input-workspace)); the tables they read are named so too (`example-data/data/migration-small-legacy.yaml`). A type for something else (a plugin's, later) stands beside them the same way. The Rust version names its files alike (`migration_small.rs`). The ids of the types stay `small` and `medium`: they name the instances in workspaces (`small-1`).

**A type is added as many times as wanted: every time makes an instance**, `{type}-{n}` (`small-1`, `small-2`, `medium-1`), `n` the first number free. An instance is

| what | where | |
| --- | --- | --- |
| a data folder of the workspace object | `item/example/{instance}/` in its partition `example` | every resource of the instance, whatever is made in it later too; an item list of its own ([dmt_impl_project.md](dmt_impl_project.md#the-workspace-object)) |
| a folder of files of the workspace | `example/{instance}/` | its local databases (`local-db/source`, `local-db/target`), its documents (`doc/explain.md` of the small example: where its imported diagrams come from), `example.yaml` (its type, when it was made, through which API system, whether it was finished) |
| run data | `run/example/{instance}/` | what the runs of its executions left |

Its resources are named after it: their names start with its short label (`S1 Legacy`, `M2 plan`), the letter of its type and its number, so two instances are told apart wherever a name is shown and the resources of one stand together in a list. A person reads an instance as its type and number (*Small 1*); the mark `EXAMPLE` stays the same everywhere ([dmt_impl_ui.md](dmt_impl_ui.md#example-resources)).

**The folder an item lies in is its mark.** An item never leaves its folder, so whatever was changed in an instance, made in it or removed from it since it was made, the folder of each of its items still says that it is an example, of which type and of which instance. Nothing else marks it: no flag in its data, no list kept beside it.

**Added, reset, removed one instance at a time** (`example/add { type }`, `example/reset { instance }`, `example/remove { instance }`, `example/list`; in the app, *Settings › Example data*; `dmt example add --type T | reset I | remove I | list`):

- **add** makes a new instance: its files, its resources, its readings, its runs where the type has them. Made half and failing, it is taken away again. The instance is listed while it is made, `isComplete` false until it is finished.
- **remove** takes the instance away whole: its data folder (the items and their versions, gone from the disk), the folder of its files, its run data, the secrets of its connections, what the entry of the workspace object says of its databases. It is refused while an execution of the instance runs. Nothing outside the instance names it ([isolated](#isolation)), so nothing else changes: your data and the other instances stay as they are.
- **reset** removes it and adds it again, the same instance, of the same type and API system, with new ids: what was changed or made in it is gone.
- **list** finds the instances by their data folders, by their records and by the folders of their files, so an instance half made, or whose files are gone, is listed and can be removed.
- `dmt example create DIR [--type T] [--webapi]` makes a new workspace holding one instance (the command line, the tests).

An instance reaches its databases directly (API system *local*) or, made with `--webapi`, through the mock Web API (`dmt local serve example/{instance}/local-db/source --port P`): each instance takes the first pair of ports no connection of the workspace names (45201 and 45202 for the first). Read through the mock Web API, a database must be served to be read, so the scans, the migration plan and the migration check plan are left to a person.

## Isolation

**The resources of an instance relate only to one another** (the rule of [dmt_core.md](dmt_core.md#example-data-is-isolated), enforced by `backend/dmt/core/isolation.py`): never to your data, never to another instance, of another type or of the same. That is what lets an instance be removed whole at any time.

- **Every write of the workspace object passes the rule** (`WorkspaceObject.put` calls `isolation_check`): what the data of the item names (by key, by path, or a file of the workspace) is found by its kind (`REFERENCE_BY_KIND`), each name resolved to the data folder it lies in, and a name crossing the boundary of an instance is refused, with the names of both sides. A file lies in a data folder too: the files of an instance (`example/{instance}/…`) in its folder, any other file of the workspace in your data; a built-in resource (an API system) and a name that is no item lie in none.
- **A new kind of item declares what it names** in `REFERENCE_BY_KIND` (`[]` when nothing outside itself); a kind written without a declaration is refused, and `tests/test_isolation.py` fails for it.
- **What is made from or for an example goes into its instance** (`folder_for`): the data folder of a new resource is the folder of everything it names, all in one; named nothing, it is your data. So a migration plan of example databases and its executions, a pool of an example database, a canvas on it, a diagram explaining an example resource, a migration check plan given its databases, a connection reading its local database, all go into the instance and go with it. Nobody makes a resource into an example by hand: the apis take no `isExample`.
- **The app offers only what may be named**: the choice of a target database follows the folder of the source, the connections of a database or a pool are of its folder, the parameters of a plan of the plan's, a diagram and what it explains of one folder (`store.folderOf`, `store.listOfFolder`), so the refusal of the backend is never what a person meets first.

| relation | where it is written | refused across |
| --- | --- | --- |
| a database reached through connections | `database.connectionList` | a connection of another folder |
| a pool of a database, its accounts | `pool.database`, `pool.connectionList` | a database or an account of another folder |
| a connection reading a local database | `connection.url` (method `local`) | the files of another instance |
| a migration plan of two databases, the scopes it is narrowed by | `mig-plan.paramList` (and its draft) | databases or scopes of two folders |
| a migration execution, its accounts, what it froze | `mig-exec.binding`, `mig-plan-frozen` (the databases a run reaches); where its plan came from is said, never followed | accounts or databases of another folder (it lies with its plan) |
| a diagram explaining resources, imported from a source | `diagram.attachList`, `diagram.import.source`, `diagram-source.path` | a resource, a source, files of another folder |
| a migration check plan given databases, accounts, migration plans | `check-plan.paramList` (and its draft) | anything of another folder |
| a migration check execution, what it froze | `check-plan-frozen` (what a run reaches); where its plan came from is said, never followed | (it lies with its plan) |
| a report of an execution, read from a file | `mig-report`, `check-report` and their parts | (names nothing) |

What lies outside the workspace object is not of the example: a query of SQL to FetchXML naming a database is of its own tool and kept as it is.

## The small example

The scenario the tool began with, at the size of a few dozen rows a side (`SMALL_SIZE`); its functions are also what the tests build on, at the sizes they ask for (`tests/fixture.py`).

```text
example-data/data/migration-small-legacy.yaml, migration-small-cloud.yaml   the tables of the two databases, in the neutral form
example-data/python/dmt_example/migration_small.py   (in Rust: example-data/rust-example/src/migration_small.rs)
  seed_rows              the rows of Legacy, and what Cloud has already (sizes and failing records by parameter)
  example_plan_decide    what a person decided in the migration plan beyond what the names told
  example_check_create   the migration check plan, showing each way a rule may be said, and its execution, run
  example_check_revise   what a person changed in it after that run: versions 3 and 4
  build                  an instance
```

| | |
| --- | --- |
| Legacy (the source) | a local database: 6 users (`CORP\…`), 10 areas, their N:N, 8 masters, 10 members, 10 properties, 20 rooms |
| Cloud (the target) | a local database: 5 of the 6 users (UPNs, other ids) and an admin, 4 of the masters (other ids), 2 of the areas with the same ids (one the same, one renamed) |
| connections | to each database one of its API system: local, or the mock Web API |
| accounts | a pool of four connections to the target |
| readings | *Scan: every table* and the option sets (global and local, with their columns) of each database; a canvas of a person on the source |
| migration plan | of Legacy into Cloud: a table map for each of its 7 tables, the tables of both sides copied into the plan, the maps proposed from the names (version 1) and decided (version 2): users found by their sign-in name (`upn`), masters found by code and the others created, members, properties and rooms by id with their columns decided (a constant, option set mappings, a local option set mapped by the column, `check-length`, columns 移管対象外), the N:N as associations |
| its options | 4 ranges a table, 5 records a page, 6 actions at once, a step by hand before the migration (*Switch off the plugins of the target*) |
| migration execution | of version 2 of the plan, frozen, the target bound to the pool; not run yet (`dmt mig-exec run`) |
| migration check | a migration check plan made from the migration plan ([chk_impl.md](chk_impl.md)), batches of 10 rows: **the users** written in the action (their sign-in name through `upn`, only the on-premises accounts with a name: a filter of *and* and *not*; the name through `nfkc`, the mail through a replacement); **the members** with their rules written into the action and the contact method through an option set mapping of the plan's own; the properties counted as well (`row-count`). Its version 2 run when the instance is made, **before the migration**: the areas and masters Cloud has found the same, the renamed area different, the rest missing; two versions changed after that run ([below](#the-versions-of-the-migration-check-plan)) |
| diagrams | *How a record is migrated* (held), and two imported from `doc/explain.md` of the instance, all attached to the migration plan |

Meant to fail or to meet something, so the logs have something to show: a member whose town is longer than Cloud holds (`check-length`), a property with no name (Cloud requires one) and its two rooms (their property is missing), the areas of the user Cloud lacks, an area Cloud has renamed (a conflict, never overwritten), an area Cloud has the same, the masters Cloud has (found by code: same).

## The medium example

Thirty-six tables of a facility and lease business and about seven thousand rows, so a migration and a migration check meet what a real database has. The tables are written once in a compact form (`TABLE_LIST`, `INTERSECT_LIST`, `CHOICE` of `example-data/python/dmt_example/migration_medium.py`; in Rust `migration_medium_table.rs`); Legacy is built from it, Cloud from it with what Cloud does otherwise (`TARGET_*`). Rows are seeded, the same every time. Names of no real system, person or company.

| pattern | where |
| --- | --- |
| hierarchies: a lookup to its own table | a region in a region, an account in an account, a task waiting for a task: written by the fixup |
| a cycle between two tables | `account.primarycontactid` → contact, `contact.parentcustomerid` → account: one of them by the fixup |
| a chain of lookups | region → area → site → building → floor → unit → lease → invoice → payment |
| several lookups to one table | a lease names its tenant (account), its contact and its guarantor (contacts); a work order its unit, the contact asking, the user assigned, the vendor |
| N:N relationships | unit–facility, contact–tag, user–area, account–site: four intersect tables, migrated as associations |
| found by key | users (sign-in name through `upn`), business units and teams (name), currencies (ISO code); facilities, charge types and check items found by code, created when Cloud lacks them |
| renamed | `new_lease` → `new_contract` (and every lookup naming it), `new_meterreading` → `new_reading`; columns (`new_monthlyrent` → `new_rentamount`, `new_address` → `new_location`) |
| option sets | global and local; a global one Cloud numbers otherwise (priority, mapped by label); a local one Cloud lacks a value of (the unit type 倉庫); state and status, written by the fixup |
| what Cloud requires | `new_contract.new_source` (a constant), the subject of a work order, a shorter address of a document (`check-length`) |
| left behind | `new_legacycode`, `new_auditlog`: 移管対象外, Cloud has no such tables |
| met in Cloud | ten accounts with the same ids (eight the same, two changed since: conflicts), the masters found by code (the same) |
| what is of concern | a table scope of Legacy, *lease business*, of eleven tables in two groups (*Places*, from a region down to a unit; *Leases*, a lease and what follows it; the unit is in both), the option sets its tables use derived from it ([dmt_core_scope.md](dmt_core_scope.md)); the migration order of every table read (nine levels, the cycle of account and contact with its lookup deferred) and of the scope ([dmt_core_database.md](dmt_core_database.md#the-migration-order-of-tables)) |

**Its migration fails only what it was made to fail, and nothing because something else did**: 3 units of the type Cloud lacks, 2 work orders without the subject Cloud requires, 1 assigned to the user Cloud lacks, 4 documents whose address is longer than Cloud keeps; none of them has anything depending on it. 46 records are found the same, 2 in conflict; everything else is created (`tests/test_example.py`). The plan warns of the unit type a person let fail, and notes the cycle and the lookups to their own tables. Its migration plan is saved as its second version, as decided. **Its migration is run when the instance is made**, and then what both sides went through before the check (`AFTER_*`, `medium_after_migration`): in Cloud 9 rows changed and 7 removed (two of them meter readings, so their count differs), a facility and a charge type registered again under a code Cloud has; in Legacy, in use until the cutover, 2 accounts changed, 2 users moved to a domain the plan's `upn` maps to nothing, 3 document addresses longer than Cloud keeps. Its migration check plan is made from the migration plan (an action per table it migrates), its second version (the meter readings counted as well, batches of 200) run after that, two versions changed since ([below](#the-versions-of-the-migration-check-plan)): **a few rows of every outcome among thousands the same**, as a check meets it in practice (5773 checked: 5735 the same, 13 different, 18 missing, 2 ambiguous, 5 not judged), so an execution derived from its problems checks 38 rows by 14 actions (`tests/test_example.py`). The small example's check is the one run before a migration.

## The versions of the migration check plan

**The migration check plan of each example is kept in four versions, as a person would have made them**, so the versions of a plan are listed, named and compared with nothing typed. Each is made through the apis a person's changes and saves go through (`plan_action_inline`, `plan_action_set`, `plan_action_add`, `plan_action_remove`, `plan_update`, `plan_save` as a new version, `version_alias_set` of `dmt/check/check_plan.py`; Rust's of `rust-check`): `example_check_create` and `example_check_revise` of `migration_small.py`, `medium_check_create` and `medium_check_revise` of `migration_medium.py`, the same functions in Rust (`check_action_by` and `check_note_spaced` shared by both types).

| version | alias | small (*S1 Check*) | medium (*M1 check*) |
| --- | --- | --- | --- |
| 1 | *as derived* | an action per table map of the migration plan, its rules taken from the map | the same, 30 actions |
| 2 | *reviewed*, kept as it was: **its execution was made from it** and run when the instance is made | the users and the members with their rules written into the action (a filter of *and* and *not*, a key through `upn`, steps, an option set mapping of the plan's own), the properties counted, batches of 10 | batches of 200, the meter readings counted as well |
| 3 | *after the first run* | the second phone of the members no longer compared and their phone compared without its hyphens on both sides (**rules changed**), the properties without a name left out (**a filter added**, a note), the count of the properties **taken out** and one of the rooms **added**, the members run first (**moved**), **the description changed** | the rules of the contacts written into the action, their mobile phone no longer compared and their mail compared whatever its case; the users of the head office only (a filter added, a note); the currencies taken out; the payments counted (added); the notes counted instead of compared (**another action of the same two tables: matched by them**, `how: key`); the counts run first; the description and the size of the batches changed |
| 4 | none: the latest, checked out | **a change of spacing alone**: the note of the users one space wider, an empty line in the description | the same |

So any two of them compared ([Two versions compared](dmt_core_plan.md#two-versions-compared)), by action and as lines, show each way two versions differ: 1 and 2 an action added and an option in the rest of the plan (the small one also actions changed, their rules written in, and a mapping); 2 and 3 a rule changed key by key, a filter added, an action taken out, added, moved, matched by its tables, a text changed in pieces; 3 and 4 nothing changed but spacing (`spacing`, `partSpacing`), said apart. **The execution of an example is made from version 2 and stays what it is** (its counts: `tests/test_example.py`): versions 3 and 4 are saved after its run, each a new version since version 2 is kept as it was. Python and Rust make the same versions, held by `TestExample` of `tests/test_rust_parity.py` (the versions listed, four pairs compared: the times and the ids each side made put aside in the lines).

## In the input workspace

**An instance added to the input workspace of Migration check input** (*Settings › Example data* in the input mode; `example/add` with the input root as `project`) is the same instance, its databases being what tables are found in there, **and one thing more: a migration check plan kept in versions** (`example-data/python/dmt_example/check_input.py`, in Rust `check_input.rs`, called by `example_add` for a project of the role `check-input`), so the tool shows a plan's history, its versions named and compared, with nothing typed:

| version | alias | what it holds |
| --- | --- | --- |
| 1 | *first draft*, kept | a row count of the table of fewest columns that has a time of creation, a row comparison of the two tables of most columns (a table renamed in the target first), its rules proposed from the columns |
| 2 | *after review*, kept | a text column compared through steps (trimmed, spaces collapsed), the note of the comparison one space wider (**a change of spacing alone**), the rows of the count narrowed (those with a time of creation), a row comparison of a third pair added |
| 3 | the latest, being written | the comparison made again under another id (the same two tables: **matched by them**, its rows per batch and a note of a rule changed), the third pair run first (**moved**), an empty line in the description (spacing again) |

Its tables are the instance's own as read (the pairs the migration plan of the instance maps), so it is a check of the example's migration, and of any type (an instance not read, behind the mock Web API, gets none, said in its steps). **It is isolated as everything of the instance is**: a versioned plan is an item of the workspace object (`input-versioned-plan`), made in the data folder of the instance, naming nothing outside itself (its option set mappings its rules' own), and gone when the instance is removed or reset. The single plans, actions, scopes and mappings of the tool are files, not items: an example writes none.

The migration check plan of the instance is kept in its four versions there too ([above](#the-versions-of-the-migration-check-plan)), so the panel of the versions of a plan of the Migration check shows aliases and comparisons there as well.

## Writing another type

A module `example-data/python/dmt_example/{for}_{type}.py` with `build(b)` (`migration_large.py`: what the type is for, then its id) and the same module in the Rust version of the app (`example-data/rust-example/src/{for}_{type}.rs`, a `pub mod` of its `lib.rs` and an arm of `instance.rs`, its rows drawn by dmt-base `py_random.rs` in python's order, so both make the same rows; held to python by `TestExample` of `tests/test_rust_parity.py`), a line of `EXAMPLE_TYPE_LIST` (and of rust-core `data_folder.rs`) (its id, label, letter, what it holds; the label and the sentence translated in `app/frontend/src/i18n-ja-data.js`, the label in `EXAMPLE_TYPE_LABEL` of `store.js`). `b` (`ExampleBuild`) says where things go and how they are named: `b.folder` (the data folder), `b.name(base)`, `b.dir(…)` and `b.rel(…)` (its files), `b.local_database`, `b.connection`, `b.database` (made into its folder), `b.step(what, text)` (what the command line prints), `b.out` (what `example/add` answers). Everything else follows from what it is made from: make it from the instance's databases and it lies in the instance. **An example names no real system** (its source is Legacy, its target Cloud), and its decisions are made through the apis a person would use, so what it shows is what the tool does.
