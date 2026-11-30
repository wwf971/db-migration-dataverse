<!-- The example data: its types, its instances, how they are kept isolated. Parent document: dmt_impl.md -->

# The Example Data: Design

**Example data is what the tools working on databases (the migration, the migration check) are tried with when no Dataverse is at hand**: databases read, a migration schema made from them with what a person decided, a plan, an execution to run, pause, kill and resume, a check plan with an execution already run and its report. The tool makes it, beside your own data in the workspace you work in, and takes it away again. SQL to FetchXML has examples of another kind (what a new query starts with: `sql2fetchxml/example/list`), which are not this.

## Types and instances

**There are several types of example**, each a scenario of its own (`EXAMPLE_TYPE_LIST` of `backend/dmt/example/build.py`, a module per type with a `build(b)`):

| type | module | what it holds |
| --- | --- | --- |
| `small` | `dmt/example/small.py` | seven tables of Legacy and Cloud, about a hundred rows ([below](#the-small-example)) |
| `medium` | `dmt/example/medium.py` | thirty-six tables, about seven thousand rows: the patterns a real database has ([below](#the-medium-example)) |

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

An instance reaches its databases directly (API system *local*) or, made with `--webapi`, through the mock Web API (`dmt local serve example/{instance}/local-db/source --port P`): each instance takes the first pair of ports no connection of the workspace names (45201 and 45202 for the first). Read through the mock Web API, a database must be served to be read, so the scans, the schema and the plan are left to a person.

## Isolation

**The resources of an instance relate only to one another** (the rule of [dmt_core.md](dmt_core.md#example-data-is-isolated), enforced by `backend/dmt/core/isolation.py`): never to your data, never to another instance, of another type or of the same. That is what lets an instance be removed whole at any time.

- **Every write of the workspace object passes the rule** (`WorkspaceObject.put` calls `isolation_check`): what the data of the item names (by key, by path, or a file of the workspace) is found by its kind (`REFERENCE_BY_KIND`), each name resolved to the data folder it lies in, and a name crossing the boundary of an instance is refused, with the names of both sides. A file lies in a data folder too: the files of an instance (`example/{instance}/…`) in its folder, any other file of the workspace in your data; a built-in resource (an API system) and a name that is no item lie in none.
- **A new kind of item declares what it names** in `REFERENCE_BY_KIND` (`[]` when nothing outside itself); a kind written without a declaration is refused, and `tests/test_isolation.py` fails for it.
- **What is made from or for an example goes into its instance** (`folder_for`): the data folder of a new resource is the folder of everything it names, all in one; named nothing, it is your data. So a plan derived from an example schema, a pool of an example database, a canvas on it, a diagram explaining an example resource, a check plan given its databases, a connection reading its local database, all go into the instance and go with it. Nobody makes a resource into an example by hand: the apis take no `isExample`.
- **The app offers only what may be named**: the choice of a target database follows the folder of the source, the connections of a database or a pool are of its folder, the parameters of a check plan of the plan's, a diagram and what it explains of one folder (`store.folderOf`, `store.listOfFolder`), so the refusal of the backend is never what a person meets first.

| relation | where it is written | refused across |
| --- | --- | --- |
| a database reached through connections | `database.connectionList` | a connection of another folder |
| a pool of a database, its accounts | `pool.database`, `pool.connectionList` | a database or an account of another folder |
| a connection reading a local database | `connection.url` (method `local`) | the files of another instance |
| a schema of two databases, what it froze | `mig-schema.source/target`, `mig-schema-frozen` | databases of two folders |
| a plan of a schema, an execution of a plan, its accounts | `mig-plan.schema`, `mig-exec.plan`, `mig-exec.binding` | (follows the schema, the plan; accounts of the plan's databases) |
| a diagram explaining resources, imported from a source | `diagram.attachList`, `diagram.import.source`, `diagram-source.path` | a resource, a source, files of another folder |
| a check plan given databases, accounts, schemas | `check-plan.paramList` | anything of another folder |
| a check execution of a plan | `check-exec.plan` | (follows the plan) |

What lies outside the workspace object is not of the example: a query of SQL to FetchXML naming a database is of its own tool and kept as it is.

## The small example

The scenario the tool began with, at the size of a few dozen rows a side (`SMALL_SIZE`); its functions are also what the tests build on, at the sizes they ask for (`tests/fixture.py`).

```text
dmt/example/small-legacy.yaml, small-cloud.yaml   the tables of the two databases, in the neutral form
dmt/example/small.py
  seed_rows              the rows of Legacy, and what Cloud has already (sizes and failing records by parameter)
  example_schema_decide  what a person decided in the schema beyond what the names told
  example_check_create   the check plan, showing each way a rule may be said, and its execution, run
  build                  an instance
```

| | |
| --- | --- |
| Legacy (the source) | a local database: 6 users (`CORP\…`), 10 areas, their N:N, 8 masters, 10 members, 10 properties, 20 rooms |
| Cloud (the target) | a local database: 5 of the 6 users (UPNs, other ids) and an admin, 4 of the masters (other ids), 2 of the areas with the same ids (one the same, one renamed) |
| connections | to each database one of its API system: local, or the mock Web API |
| accounts | a pool of four connections to the target |
| readings | *Scan: every table* and the option sets (global and local, with their columns) of each database; a canvas of a person on the source |
| migration | a schema of Legacy into Cloud, its 7 tables frozen with what Cloud has: users found by their sign-in name (`upn`), masters found by code and the others created, members, properties and rooms by id with their columns decided (a constant, option set maps, a local option set mapped by the column, `check-length`, columns 移管対象外), the N:N as associations |
| plan | 4 ranges a table, 5 records a page, a manual action before the migration |
| execution | of the plan, the target bound to the pool |
| check | a check plan made from the schema ([chk_impl.md](chk_impl.md)), batches of 10 rows: **the users** written in the action (their sign-in name through `upn`, only the on-premises accounts with a name: a filter of *and* and *not*; the name through `nfkc`, the mail through a replacement); **the members** with their rules written into the action and the contact method through an option set map of the plan's own; the properties counted as well (`row-count`). Run when the instance is made, **before the migration**: the areas and masters Cloud has found the same, the renamed area different, the rest missing |
| diagrams | *How a record is migrated* (held, attached to the plan); two imported from `doc/explain.md` of the instance, attached to the schema |

Meant to fail or to meet something, so the logs have something to show: a member whose town is longer than Cloud holds (`check-length`), a property with no name (Cloud requires one) and its two rooms (their property is missing), the areas of the user Cloud lacks, an area Cloud has renamed (a conflict, never overwritten), an area Cloud has the same, the masters Cloud has (found by code: same).

## The medium example

Thirty-six tables of a facility and lease business and about seven thousand rows, so a migration and a check meet what a real database has. The tables are written once in a compact form (`TABLE_LIST`, `INTERSECT_LIST`, `CHOICE` of `dmt/example/medium.py`); Legacy is built from it, Cloud from it with what Cloud does otherwise (`TARGET_*`). Rows are seeded, the same every time. Names of no real system, person or company.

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

**Its migration fails only what it was made to fail, and nothing because something else did**: 3 units of the type Cloud lacks, 2 work orders without the subject Cloud requires, 1 assigned to the user Cloud lacks, 4 documents whose address is longer than Cloud keeps; none of them has anything depending on it. 46 records are found the same, 2 in conflict; everything else is created (`tests/test_example.py`). The plan warns of the unit type a person let fail, and notes the cycle and the lookups to their own tables. Its check plan is made from the schema (an action per table it migrates, the meter readings counted as well), batches of 200, run when the instance is made.

## Writing another type

A module `dmt/example/{type}.py` with `build(b)`, a line of `EXAMPLE_TYPE_LIST` (its id, label, letter, what it holds; the label and the sentence translated in `app/frontend/src/i18n-ja-data.js`, the label in `EXAMPLE_TYPE_LABEL` of `store.js`). `b` (`ExampleBuild`) says where things go and how they are named: `b.folder` (the data folder), `b.name(base)`, `b.dir(…)` and `b.rel(…)` (its files), `b.local_database`, `b.connection`, `b.database` (made into its folder), `b.step(what, text)` (what the command line prints), `b.out` (what `example/add` answers). Everything else follows from what it is made from: make it from the instance's databases and it lies in the instance. **An example names no real system** (its source is Legacy, its target Cloud), and its decisions are made through the apis a person would use, so what it shows is what the tool does.
