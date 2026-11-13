<!-- The project: the folder of one migration. Parent document: dmt_impl.md -->

# The Project: Design

A **project** is the folder of one migration. It is a project because it holds `dmt-project.yaml`; everything else is found in it by convention, and a folder is made by its first item, never empty.

```text
{project}/
  dmt-project.yaml        { id, name, description, docPage: ./doc, schema: { object, category },
                            sql2fetchxml: { object }, timeCreated }
  .gitignore              what git keeps out (below)
  doc/                    the doc page of the project (react-doc): its documents, and in .doc-page/ its
                          frontend objects: the migration schema, and one per database holding what was
                          read from it, its canvases among it (dmt_impl_doc_page.md, dmt_impl_schema.md)
  database/{id}.yaml      the databases (dmt_impl_connection.md#databases)
  connection/{id}.yaml    the connections (dmt_impl_connection.md#connections)
  secret/{id}.yaml        the secrets of the connections, mode 600
  pool/{id}.yaml          connection pools (dmt_impl_connection.md#connection-pools)
  message/message.jsonl   what was asked of the tool and what it answered (dmt_impl_message.md)
  plan/{id}/plan.yaml     the plans (dmt_impl_plan.md#where-a-plan-lies)
  execution/{id}--{name}/ the executions, each with its verifications (dmt_impl_execution.md)
  local-db/{db}/          local databases of a rehearsal, when the project has any (dmt_impl_connection.md#the-local-database)
  doc-server.lock, .log   the react-doc server of the doc page while it runs (dmt_impl_doc_page.md#serving-it)
```

- **`schema.object`** names the frontend object of the doc page that is the migration schema (`frontend:{id}`), **`schema.category`** the category of its items a plan reads (`real`, `example`: the first folder of their paths). `schema/bind` sets both.
- **`sql2fetchxml.object`** names the frontend object holding the SQL queries kept ([The queries kept](s2f_impl_query.md)); it is made by the first query.
- A project is found the way git finds a repository: the folder named (`--project`, the `project` parameter of an api), else the current folder or the nearest one above holding `dmt-project.yaml`.
- **What a project kept before** the object of a database held what is read from it (`snapshot/`, `canvas/`) is no longer read, and is removed when the project is met (`Project.legacy_remove`).
- The doc page is a folder of the project (`docPage`, `./doc` by default), not the project itself: the project holds run data written many times a second (journals, batch files), which the file watcher of react-doc has no reason to see.

## The resources as a graph

**Every resource of a project has a path**, the path of what holds it is its parent, and it may use other resources. `project/graph` (`dmt/core/graph.py`, `dmt graph`) answers all of it at once; the path system of the app is this one ([The path system](dmt_impl_ui.md#the-path-system)), and its side panel and overview are drawn from this answer alone.

```text
/                                   the overview: everything (the project itself is not a node)
/api, /api/{id}                     the API systems: built in
/connection, /connection/{id}       a kind of many has a collection, which holds its resources
/database, /database/{id}
/database/{id}/canvas/{id}          a database holds its canvases
/pool, /pool/{id}                   the pools: their kind stands under the connections (its parent)
/schema                             the migration schema is one
/plan, /plan/{id}
/execution, /execution/{id}
/execution/{id}/plan                an execution holds the plan it runs: its own copy, frozen
/execution/{id}/verification/{id}   and its verifications

node   { path, parent, kind, label, text, status?, isCollection? }
edge   { source, target, label }: source uses target
         a database its API system (speaks) and its connections (reached through; also reached
         through), a pool its database (connections to) and its connections (account), an execution
         its pools (source through, target through), a plan its
         two databases (source, target) and the migration schema (derived from); an execution the plan it
         was made from (made from), which is where its own plan came from, not what it runs
```

The queries kept by the SQL to FetchXML tool are a second graph of the same form, with a root of its own (`sql2fetchxml/graph`, `/sql2fetchxml/…`: [As resources](s2f_impl_query.md#as-resources)); `project/graph` does not hold them, so the overview of a migration shows the resources of the migration alone.

A node made by the example says so (`isExample`); an edge that is one of many of a kind says so (`isMany`: the accounts of a pool), for a drawing of everything to leave out. `status` is the state of the thing where it has one (an execution's, a verification's; a plan's worst problem; `pending` for a database nothing was read from and for a schema not bound); an API system says it is built in (`isBuiltIn`) and whether a driver speaks it. A new kind of resource adds its nodes and edges here, and is then in the path bar, the side panel and the overview without more.

## Renaming

**Every resource a person named is renamed the same way, by its path**: `resource/rename { path, name }` (`dmt/core/resource_rename.py`; `dmt rename PATH NAME`; in the app, the pencil beside the name on its page). A name is for people: the id and the path stay, so nothing naming the resource has to follow, and the folder of an execution keeps the name it was made under. A database renamed renames its object, whose folder follows. A query and a group of the SQL to FetchXML tool are renamed the same way, by their paths. What is not renamed says why: an API system is built in, the plan of an execution is frozen.

## The data folder

What the tool keeps for whoever uses it on a machine, outside any project (`dmt/core/home.py`): `DMT_DATA_DIR`, else `~/.config/dmt`.

```text
{data}/
  recent.yaml       the projects opened last; the first is the one the app opens when it starts
  project/{slug}/   the projects made without naming a folder
  app-state.json    what the app keeps for itself (the python it found)
  config.yaml       the settings of the machine; ui-state.json: the shape the app was left in (dmt_impl_config.md)
```

`project/init` and `example/create` take a folder, or none: then the project is made in `project/` of the data folder, in a folder named after it (the example in `example`, `example-2` ...). `home/get` answers the data folder and its projects: those opened last, the latest first, then those standing in `project/` that were never opened. `home/workspace` answers the one to work in, so that a client never starts by asking for one: the project opened last, else the first standing in the data folder, else a new one made there, in `project/workspace` of it. The app sets `DMT_DATA_DIR` to a folder a new build never replaces ([The data folder](dmt_impl_ui.md#the-data-folder)).

## What git keeps

The `.gitignore` written by `project/init`:

| | |
| --- | --- |
| `secret/` | always: the secrets of the connections |
| `*.tmp`, `*.lock` | what a write or a run leaves while it works |
| `execution/*/data/`, `execution/*/verification/*/data/` | the rows read from a database: real data. A project of example data may keep them |

Everything else (the resources, what was read from the databases, the plans, the journals and results of the executions) is the record of the migration and is meant to be kept. The real items of the migration schema are kept out by the doc page itself, through the partition `real` of the type ([Partitions](dmt_impl_schema.md#what-the-real-type-adds)).

## The apis

`project/init { dir?, name, description, isDocPage }` (the project file, the `.gitignore`, and the doc page through react-doc), `project/get`, `project/update`, `project/open { dir }`, `project/graph`, `resource/rename { path, name }`, `home/get`, `home/workspace`, `project/recent/list` (the last projects opened), `project/forget { dir }` (off that list; its folder is left as it is).
