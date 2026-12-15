<!-- The core semantic model of db-migration-tool: its resources (connections, databases, scopes, migration plans, their executions and reports, diagrams, migration check plans, their executions and reports, the config), how they relate, where they are kept. Kept small: each resource has a document of its own, dmt_core_{resource}.md. Parent document: dmt_impl.md -->

# The Core Model

What the tool is about, in resources. Each has a document of its own; how the layers below implement them is in `dmt_impl_{layer}.md`.

```text
connection ─┐ reach, as an account            config        what the app is set to (layers)
pool ───────┘                                  diagram       explains any resource (optional)
     │
database ───── readings: table list, option sets, canvases (a version per reading)
     │         scopes: sets of its tables, of its option sets (what is of concern)
     │         migration orders of its tables, computed from a reading
     │  source, target: said by a plan (its parameters), never by the database
     ▼
mig-plan ───── one document in versions (dmt_core_plan.md): its own tables (copied once) + table maps
     │           (columns) + option set mappings + steps by hand; what it compiles to (operator nodes,
     │           actions with dependencies, groups) computed whenever it is read
     │  frozen into a resource of its own by an execution (says which version it came from, follows none of it)
     ▼
mig-exec ───── runs bound to accounts; per action: a log, per record: an outcome
     │  at any moment, written as a file
     ▼
mig-report ─── counts by table, every action, what the runs did; a file read again, read only

database ×2 (+ mig-plan) ┄┄▶ check-plan ┄┄▶ check-exec ──▶ check-report     the migration check (post-migration), beside the migration
                 named by its parameters  │  a document in versions,  │  froze the plan into a resource of its own:
                 (bound, rebound); a      │  holding its own tables   │  says which version it came from, follows none
                 table read there copied  │  (each assumed to be in a database parameter, kept in versions)
                 into it once             │  (+ scopes: its tables and option sets of concern)
```

Each resource is a kind of data item of the type `db-migration.workspace` (`react-doc-package/db-migration-tool/type.yaml`; react-doc: `main/doc_page_impl_type.md#kinds-of-data-items`): a connection's shape is a schema there, the one the backend checks; what a read leaves behind (table and choice names, canvases, a frozen reading) is internal to the tool, registered nowhere.

| resource | path | what it is | document |
| --- | --- | --- | --- |
| connection, pool | `/connection/{id}`, `/pool/{id}` | how a database is reached and as whom; several accounts worked side by side | [dmt_core_connection.md](dmt_core_connection.md) |
| database | `/database/{id}` | a database instance, and what was read from it | [dmt_core_database.md](dmt_core_database.md) |
| scope | `/database/{id}/scope/{id}`, `/mig-plan/{id}/scope/{id}`, `/check/plan/{id}/scope/{id}` | a set of tables, or of option sets, kept under a database or a plan: what is of concern, with groups inside it | [dmt_core_scope.md](dmt_core_scope.md) |
| migration order | `/database/{id}/order/{id}` | the order the tables of a database can be migrated in, told from their lookups: levels, cycles | [dmt_core_database.md](dmt_core_database.md#the-migration-order-of-tables) |
| a plan, of either kind | | one document kept in versions, on tables of its own, depending on what it names by name; frozen by an execution | [dmt_core_plan.md](dmt_core_plan.md) |
| migration plan (移行計画) | `/mig-plan/{id}` | what should happen between a source and a target database, and how: its tables, a table map each, option set mappings, steps by hand; what it compiles to (operator nodes, actions with dependencies), computed whenever it is read | [dmt_core_mig_plan.md](dmt_core_mig_plan.md) |
| migration execution (移行実行) | `/mig-exec/{id}` | a migration plan frozen into a resource of its own and run: state, accounts bound per run, action logs, record outcomes | [dmt_core_mig_exec.md](dmt_core_mig_exec.md) |
| migration execution report (移行実行レポート) | `/mig-exec/{id}/report`, `/mig-report/{key}` | what an execution did, at any moment of it; written as a file, read again read only | [dmt_core_mig_exec.md](dmt_core_mig_exec.md#its-report) |
| diagram | `/diagram/{id}` | an explanatory card diagram, held or imported, attached to any resource | [dmt_core_diagram.md](dmt_core_diagram.md) |
| migration check plan (移行検証計画) | `/check/plan/{id}` | whether the rows of source tables are in target tables, and the same: a series of check actions on the parameters it depends on, by name (databases, and, optionally, migration plans to take rules from); **one document kept in versions** | [chk_impl.md](chk_impl.md#the-check-plan) |
| migration check execution (移行検証実行), its report (移行検証実行レポート) | `/check/exec/{id}`, `…/report`, `/check/report/{key}` | a migration check plan frozen into a resource of its own and run in batches; at any moment, the receipts of its actions as a report, written as a file. **One may be derived from another**: the rows of some outcomes it found checked again, in the plan it froze narrowed to them ([A derived execution](chk_impl.md#a-derived-execution)) | [chk_impl.md](chk_impl.md#the-execution) |
| config | (the header's menu) | the semantic settings of the app, as stacked layers | [dmt_core_config.md](dmt_core_config.md) |

**Beside the resources, a tool may hold plugins**: small tools of their own (a database asked directly, two tables compared), each instance keeping what it keeps in a folder of its own of the workspace (`plugin/{tool}/{instance}/`), no item of the workspace object and no resource of the model; what a plugin needs of the tool (a database) it names and tolerates when it is gone. Their model is a document of its own: [dmt_core_plugin.md](dmt_core_plugin.md).

**Where the model is going** (being built: what is, [its Status](dmt_core_resource.md#status)): everything above said as resources of kinds declared once, each with its actions (what each takes and gives), the items it holds and their types, and how an item leaves it (a file, loaded again; a special export for people, one way); a plugin a kind in a folder of its own, in python, Rust or both, one instance a workspace. [dmt_core_resource.md](dmt_core_resource.md), on the type system of `types/README.md`.

## Where it is kept

**Every resource is data items of a frontend object** (react-doc `main/doc_page_impl_obj_frontend.md`), in the doc page of the workspace (`{workspace}/doc`), written by the tool itself in the files of react-doc's asset layer, so react-doc reads them as any object and no react-doc has to run ([dmt_impl_project.md](dmt_impl_project.md#the-workspace-object)):

| object | type | holds |
| --- | --- | --- |
| the workspace object | `db-migration.workspace` | every resource above but the config, each as one item or a few, related **by key** |
| the config object | `app-config.config` (react-doc package `app-config`) | the config layers ([dmt_core_config.md](dmt_core_config.md)) |

**The data folders of a workspace are folders of the workspace object**, and the app reads all of them at once:

| data folder | where | |
| --- | --- | --- |
| Your data | the partition `real` | everything a person makes, the default; kept out of git |
| An example instance | `example/{instance}` in the partition `example` (`small-1`, `medium-2`) | **managed by the tool**: an instance of a type of example, added as many times as wanted, reset and removed whole (`example/add`, `/reset`, `/remove`); what it is made of beside its items (its local databases, its documents) lies in the folder `example/{instance}/` of the workspace ([dmt_impl_example.md](dmt_impl_example.md)). Kept by git |
| A file opened as External | `external/{id}` in the partition `external` | **the file is the truth**: its items while it is open, worked on where the file is, saved into it, thrown away, closed; out of git ([dmt_impl_file.md](dmt_impl_file.md#external)) |

A resource is an example because it lies in the folder of an instance, which says of which type and which instance, whatever became of the resource since; whatever is made from a resource goes into its data folder, so an execution of an example plan is of the same instance and goes with it when the instance is removed. **The examples are shown or hidden together** (the config `example.isHidden`, switched on the landing page of every tool and in the settings): hidden, they are left out of every list and diagram of resources. A workspace is one folder at a time ([dmt_impl_project.md](dmt_impl_project.md#data-folders)), and every tool works in the same one.

**Every major resource can be a file** ([dmt_impl_file.md](dmt_impl_file.md)): a connection, a pool, a database with its active reading, a migration plan with its tables and scopes, a migration check plan with its scopes, a diagram, a report of an execution (with the plan as frozen and the execution as it was, as chosen); written as one YAML file or a zip of YAML files, with what it names outside itself by key and name. A file is exported, imported as a copy (its id kept when free), or **opened as External**: its items are a data folder of their own while it is open (above), its changes kept beside it (`{name}-temp`) until they are saved into it (the file before kept as `{name}-back`). What it names is a need, never a requirement: not found where it is opened, it is an abnormality of the resource, rebound there. What is made from an External resource lies in your data. A tool takes a file of a kind it shows and says which tool takes any other.

Two things are not items, on purpose:

- **secrets** (`secret/{connection}.yaml`, mode 600, never in git): an item is versioned and read by anyone who reads the doc page;
- **run data** of an execution (`run/{partition}/{exec}/`: its journal, its record outcomes): appended many times a second, never a version of anything; the item of the execution says what it is, the run folder what happened ([dmt_core_mig_exec.md](dmt_core_mig_exec.md#where-it-is-kept)).

## Example data is isolated

**The resources of an example instance relate only to one another.** Never to your data, never to another instance, whether of another type or of the same one: a migration plan of two databases of one instance, a pool of an example database holding accounts of that instance, a check plan given what one instance has, a diagram explaining resources of one instance. So an instance is removed whole at any time, whatever was changed, made or removed in it since, and nothing outside it is left naming what is gone.

| between | a relation is |
| --- | --- |
| your data and your data | allowed |
| the resources of one instance | allowed |
| your data and an instance, in either direction | refused |
| two instances (two types, or two of one type) | refused |
| a file opened as External and your data, or another file open | allowed: it is your data while it is open ([dmt_impl_file.md](dmt_impl_file.md#the-rule-of-the-data-folders)) |
| a file opened as External and an instance | refused |

- A relation is whatever an item names in its data (a key, a path, a file of the workspace). **Every write is checked** (`backend/dmt/core/isolation.py`, called by the one place items are written; in Rust `rust-core/src/isolation.rs`, by `Workspace::put`), and a new kind of item declares what it names, or is refused (in each of the two that writes it). **Where something came from, said as an annotation, is no relation** (an execution saying which version of which plan it was made from, a table of a plan saying which reading it was copied from): never followed, never declared, nothing to break.
- **What is made from or for a resource lies in its data folder**; what names nothing lies in your data. A person may add to an example (a canvas on its database, a pool of it, an execution of its plan): it becomes part of the instance and goes with it.
- What a built-in resource is (an API system) lies in no folder: anyone may name it.
- The app offers only what may be named: a choice of what a resource relates to lists those of its folder.

The rule, its implementation and the types of example: [dmt_impl_example.md](dmt_impl_example.md#isolation).

## The order of a list

**A list of things a person makes and names, whose order means nothing of its own, stands in the order the person gives it**: a row or an icon dragged to another place (`ReorderTable`, `ItemGallery` of react-comp-misc's Material UI kit, `@react-comp-misc/mui/README.md#ranks`), and the side panel shows the things in that order too. Each thing keeps a **rank** (`rank`, a text of `backend/dmt/util/rank.py`, compared as texts are), and **a thing gets its rank the first time its order has to be kept**: a list nobody has dragged has no ranks, the ranked come first by rank, the unranked after them in the order they were made. A move gives the thing a rank between its new neighbours, and ranks the unranked it passes; nothing else is written. The api of each is `{kind}/move { id, before?, after? }` (right before one, right after one, or the last with neither).

**The things of one data folder are put in order among themselves** (`backend/dmt/core/resource_order.py`): the folders stand together, in the order their first thing comes, so an example instance is ordered within itself and nothing of another folder is written when one of its things moves; dropped beside a thing of another folder, it moves nothing, and the app says why. **A place in a list is no change of the thing**: its rank is written in place, never as a version of it, and a plan keeps its rank beside its versions ([A document in versions](dmt_core_plan.md#a-document-in-versions)). **A copy read from a file comes unranked** (`pack_rank_dropped` of `dmt/file/file_import.py`): the rank it had where it was written placed it among other things, none of which are here; it stands after the ranked until it is moved. A file opened as External keeps its rank (a data folder of its own).

| list | kept | api |
| --- | --- | --- |
| connections | `rank` of the connection, one order for all of them | `connection/move` ([dmt_core_connection.md](dmt_core_connection.md)) |
| databases | `rank` of the database | `database/move` ([dmt_core_database.md](dmt_core_database.md)) |
| migration plans, migration check plans | `rank` of its draft (`{id}.draft`) | `mig-plan/move`, `check/plan/move` ([dmt_core_plan.md](dmt_core_plan.md#a-document-in-versions)) |
| diagrams, the places they are imported from | `rank` of the diagram, of the source | `diagram/move`, `diagram/source/move` ([dmt_core_diagram.md](dmt_core_diagram.md)) |
| the scopes of a holder | `rank` of the scope, among those of its type | `scope/move` ([dmt_core_scope.md](dmt_core_scope.md#in-the-app)) |
| the items of a scope | `rank` of the item | `scope/item/move` ([dmt_core_scope.md](dmt_core_scope.md)) |
| the resources of Migration check input, a kind at a time | a rank per resource **beside** the files of the resources (`input/rank.yaml`: the format of a resource says nothing of its place) | `check-input/resource/move` ([chk_impl_input.md](chk_impl_input.md#the-resources)) |
| the queries, the T-SQL texts and their groups of sql2fetchxml | `rank` of each in its entry, among its place | `sql2fetchxml/tree/move` ([s2f_impl_query.md](s2f_impl_query.md#the-tree-of-a-conversion)) |

**A list whose order means something keeps it, and is not dragged**: the executions and the reports (by when), a migration order (computed), the check actions of a plan (run in that order), the layers of the config (by precedence), the connections of a database (the first is its default), and what a plan holds in its versions (its table maps, its tables, its rules: a move there is a change of the plan). Every log, version and problem stands as it happened. A list shown sorted by a column, on top of the ranks, is for later (`@react-comp-misc/mui/README.md#order-todo`).

## Principles

**The principles of the tool are one document, [dmt_core_principle.md](dmt_core_principle.md)**, those of the model among them ([The model](dmt_core_principle.md#the-model): example data managed and never mixed, work on what is of concern, freeze what is run into a resource of its own, **depend by name and tolerate what is not found**, roles belong to the relation, reading is an action, a problem never an exception, a document a person works on kept in versions, never overwrite in the target). Every change keeps them.
