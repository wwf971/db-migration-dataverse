<!-- The core semantic model of db-migration-tool: its resources, how they relate, where they are kept. Kept small: each resource has a document of its own, dmt_core_{resource}.md. Parent document: dmt_impl.md -->

# The Core Model

What the tool is about, in resources. Each has a document of its own; how the layers below implement them is in `dmt_impl_{layer}.md`.

```text
connection ─┐ reach, as an account            config        what the app is set to (layers)
pool ───────┘                                  diagram       explains any resource (optional)
     │
database ───── readings: table list, option sets, canvases (a version per reading)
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
```

Each resource is a kind of data item of the type `db-migration.workspace` (`react-doc-package/db-migration-tool/type.yaml`; react-doc: `main/doc_page_impl_type.md#kinds-of-data-items`): a connection's shape is a schema there, the one the backend checks; what a read leaves behind (table and choice names, canvases, a frozen reading) is internal to the tool, registered nowhere.

| resource | path | what it is | document |
| --- | --- | --- | --- |
| connection, pool | `/connection/{id}`, `/pool/{id}` | how a database is reached and as whom; several accounts worked side by side | [dmt_core_connection.md](dmt_core_connection.md) |
| database | `/database/{id}` | a database instance, and what was read from it | [dmt_core_database.md](dmt_core_database.md) |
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

**The data folders of a workspace are the partitions of the workspace object**, each a folder of its own (`item/{partition}/`), and the app reads all of them at once:

| data folder | partition | |
| --- | --- | --- |
| Example data | `example` | **managed by the tool**: there only while the workspace holds the example, added, reset and removed as a whole (`example/add`, `/reset`, `/remove`); what it is made of beside its items (its local databases, its documents) lies in the folder `example/` of the workspace. Kept by git |
| Your data | `real` | everything a person makes, the default; kept out of git |

A resource is an example because it lies in `example`; whatever is made from a resource goes into its partition, so a plan derived from the example schema is example data and goes with it when the example is removed. **The example is shown or hidden as a whole** (the config `example.isHidden`, switched on the landing page of every tool and in the settings): hidden, it is left out of every list and diagram of resources. A workspace is one folder at a time ([dmt_impl_project.md](dmt_impl_project.md#data-folders)), and every tool works in the same one.

Two things are not items, on purpose:

- **secrets** (`secret/{connection}.yaml`, mode 600, never in git): an item is versioned and read by anyone who reads the doc page;
- **run data** of an execution (`run/{partition}/{exec}/`: its journal, its record outcomes): appended many times a second, never a version of anything; the item of the execution says what it is, the run folder what happened ([dmt_core_mig_exec.md](dmt_core_mig_exec.md#where-a-run-is-kept)).

## Principles

- **Example data is managed, never mixed.** The example is a data folder the tool makes and takes away whole; nothing a person makes from scratch is written into it, and removing it leaves the other data folders as they are.
- **Freeze what is built on.** What a later resource is built from is copied into it with where it came from (object, item key, version): a schema freezes the readings it maps, an execution the version of the plan it runs, a check execution its check plan resolved. A newer reading or plan changes nothing until a person takes it.
- **Roles belong to the relation.** A database is neither source nor target; a schema makes one its source and one its target (the same database may be both).
- **Reading is an action**, never a side effect of looking; so is everything else done to a resource: a request sent to it, its result the reply ([dmt_impl_message.md](dmt_impl_message.md)).
- **What cannot be resolved is a problem, never an exception**: a schema, a plan, an import of a diagram say what is wrong where, and keep working on the rest.
- **Never overwrite in the target.** A record found there already is compared: the same is passed over, a different one is a conflict, logged and left as it is ([dmt_core_mig_exec.md](dmt_core_mig_exec.md#a-record)).
