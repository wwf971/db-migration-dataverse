<!-- The core semantic model of db-migration-tool: its resources (connections, databases, scopes, migration schemas, plans, executions, diagrams, check plans, the config), how they relate, where they are kept. Kept small: each resource has a document of its own, dmt_core_{resource}.md. Parent document: dmt_impl.md -->

# The Core Model

What the tool is about, in resources. Each has a document of its own; how the layers below implement them is in `dmt_impl_{layer}.md`.

```text
connection ─┐ reach, as an account            config        what the app is set to (layers)
pool ───────┘                                  diagram       explains any resource (optional)
     │
database ───── readings: table list, option sets, canvases (a version per reading)
     │         scopes: sets of its tables, of its option sets (what is of concern)
     │         migration orders of its tables, computed from a reading
     │  source, target: said by a schema, never by the database
     ▼
mig-schema ─── frozen readings of both sides + table maps (columns) + option set maps
     │  derived from
     ▼
mig-plan ───── operator nodes + actions (dependencies, groups)
     │  executed by (a frozen version)
     ▼
mig-exec ───── runs bound to accounts; per action: a log, per record: an outcome

database ×2 (+ mig-schema) ──▶ check-plan ──▶ check-exec ──▶ check-report     the data check, beside the migration
                                (+ scopes: its tables and option sets of concern)
```

Each resource is a kind of data item of the type `db-migration.workspace` (`react-doc-package/db-migration-tool/type.yaml`; react-doc: `main/doc_page_impl_type.md#kinds-of-data-items`): a connection's shape is a schema there, the one the backend checks; what a read leaves behind (table and choice names, canvases, a frozen reading) is internal to the tool, registered nowhere.

| resource | path | what it is | document |
| --- | --- | --- | --- |
| connection, pool | `/connection/{id}`, `/pool/{id}` | how a database is reached and as whom; several accounts worked side by side | [dmt_core_connection.md](dmt_core_connection.md) |
| database | `/database/{id}` | a database instance, and what was read from it | [dmt_core_database.md](dmt_core_database.md) |
| scope | `/database/{id}/scope/{id}`, `/check/plan/{id}/scope/{id}` | a set of tables, or of option sets, kept under a database or a check plan: what is of concern, with groups inside it | [dmt_core_scope.md](dmt_core_scope.md) |
| migration order | `/database/{id}/order/{id}` | the order the tables of a database can be migrated in, told from their lookups: levels, cycles | [dmt_core_database.md](dmt_core_database.md#the-migration-order-of-tables) |
| migration schema | `/mig-schema/{id}` | what should happen between a source and a target database, on frozen readings of both | [dmt_core_mig_schema.md](dmt_core_mig_schema.md) |
| migration plan | `/mig-plan/{id}` | how it happens: operator nodes and actions with dependencies | [dmt_core_mig_plan.md](dmt_core_mig_plan.md) |
| migration execution | `/mig-exec/{id}` | a plan run: state, accounts bound per run, action logs, record outcomes | [dmt_core_mig_exec.md](dmt_core_mig_exec.md) |
| diagram | `/diagram/{id}` | an explanatory card diagram, held or imported, attached to any resource | [dmt_core_diagram.md](dmt_core_diagram.md) |
| check plan | `/check/plan/{id}` | whether the rows of source tables are in target tables, and the same: a series of check actions on the databases it is given as parameters (and, optionally, migration schemas to take rules from) | [chk_impl.md](chk_impl.md#the-check-plan) |
| check execution, report | `/check/exec/{id}`, `…/report` | a check plan frozen and run in batches; complete, the receipts of its actions as a report | [chk_impl.md](chk_impl.md#the-execution) |
| config | (the header's menu) | the semantic settings of the app, as stacked layers | [dmt_core_config.md](dmt_core_config.md) |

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

A resource is an example because it lies in the folder of an instance, which says of which type and which instance, whatever became of the resource since; whatever is made from a resource goes into its data folder, so a plan derived from an example schema is of the same instance and goes with it when the instance is removed. **The examples are shown or hidden together** (the config `example.isHidden`, switched on the landing page of every tool and in the settings): hidden, they are left out of every list and diagram of resources. A workspace is one folder at a time ([dmt_impl_project.md](dmt_impl_project.md#data-folders)), and every tool works in the same one.

Two things are not items, on purpose:

- **secrets** (`secret/{connection}.yaml`, mode 600, never in git): an item is versioned and read by anyone who reads the doc page;
- **run data** of an execution (`run/{partition}/{exec}/`: its journal, its record outcomes): appended many times a second, never a version of anything; the item of the execution says what it is, the run folder what happened ([dmt_core_mig_exec.md](dmt_core_mig_exec.md#where-a-run-is-kept)).

## Example data is isolated

**The resources of an example instance relate only to one another.** Never to your data, never to another instance, whether of another type or of the same one: a schema of two databases of one instance, a pool of an example database holding accounts of that instance, a check plan given what one instance has, a diagram explaining resources of one instance. So an instance is removed whole at any time, whatever was changed, made or removed in it since, and nothing outside it is left naming what is gone.

| between | a relation is |
| --- | --- |
| your data and your data | allowed |
| the resources of one instance | allowed |
| your data and an instance, in either direction | refused |
| two instances (two types, or two of one type) | refused |

- A relation is whatever an item names in its data (a key, a path, a file of the workspace). **Every write is checked** (`backend/dmt/core/isolation.py`, called by the one place items are written), and a new kind of item declares what it names, or is refused.
- **What is made from or for a resource lies in its data folder**; what names nothing lies in your data. A person may add to an example (a canvas on its database, a pool of it, a plan of its schema): it becomes part of the instance and goes with it.
- What a built-in resource is (an API system) lies in no folder: anyone may name it.
- The app offers only what may be named: a choice of what a resource relates to lists those of its folder.

The rule, its implementation and the types of example: [dmt_impl_example.md](dmt_impl_example.md#isolation).

## Principles

- **Example data is managed, never mixed.** An example instance is a data folder the tool makes and takes away whole, isolated from your data and from every other instance ([above](#example-data-is-isolated)); nothing a person makes from scratch is written into it, and removing it leaves the other data folders as they are.
- **Work on what is of concern.** A real database holds thousands of tables: a scope says which are of concern, and what would work on the whole database works on what a scope keeps of it ([dmt_core_scope.md](dmt_core_scope.md)); the tool proposes what names and types tell, and a person decides ([dmt_impl_suggest.md](dmt_impl_suggest.md)).
- **Freeze what is built on.** What a later resource is built from is copied into it with where it came from (object, item key, version): a schema freezes the readings it maps, an execution the version of the plan it runs, a check execution its check plan resolved. A newer reading or plan changes nothing until a person takes it.
- **Roles belong to the relation.** A database is neither source nor target; a schema makes one its source and one its target (the same database may be both).
- **Reading is an action**, never a side effect of looking; so is everything else done to a resource: a request sent to it, its result the reply ([dmt_impl_message.md](dmt_impl_message.md)).
- **What cannot be resolved is a problem, never an exception**: a schema, a plan, an import of a diagram say what is wrong where, and keep working on the rest.
- **Never overwrite in the target.** A record found there already is compared: the same is passed over, a different one is a conflict, logged and left as it is ([dmt_core_mig_exec.md](dmt_core_mig_exec.md#a-record)).
