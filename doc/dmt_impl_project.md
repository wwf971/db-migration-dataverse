<!-- The project: the folder of one workspace; the workspace object; the resources as a graph; renaming; the layout before. Parent document: dmt_impl.md -->

# The Project: Design

A **project** is the folder of one workspace of migrations; the app calls it the workspace and never starts from it ([dmt_impl_ui.md](dmt_impl_ui.md)). It is a project because it holds `dmt-project.yaml`; everything else is found in it by convention, and a folder is made by its first item, never empty.

```text
{project}/
  dmt-project.yaml        { id, name, description, docPage: ./doc, workspaceObject: frontend:{id},
                            configObject: frontend:{id}, sql2fetchxml: { object }, timeCreated }
  .gitignore              what git keeps out (below)
  doc/                    the doc page of the project (react-doc): in .doc-page/object-frontend/ the
                          workspace object, the config object, the object of the queries kept
  secret/{id}.yaml        the secrets of the connections, mode 600
  run/{folder}/{exec}/    what the runs of an execution did, by the data folder of the execution: run/real/,
                          run/example/{instance}/ (dmt_impl_execution.md)
  message/message.jsonl   what was asked of the tool and what it answered (dmt_impl_message.md)
  export/                 the files actions made (an ER diagram, an Excel list, a resource written as a file for a browser)
  plugin/{tool}/{instance}/   what each plugin a tool holds keeps, a folder an instance (dmt_core_plugin.md#an-instance)
  external/{id}.yaml      a file opened as External here: where it is, what it holds, the file and its temp as last
                          read or written (dmt_impl_file.md#external)
  local-db/{db}/          local databases of a rehearsal, when the project has any (dmt_impl_connection.md#the-local-database)
  example/{instance}/     the files of an example instance (small-1, medium-2): its local databases, its
                          documents, example.yaml (dmt_impl_example.md); managed by the tool
  .legacy/{time}/         the folders of the layout before, moved aside when it was adopted (below)
  doc-server.lock, .log   the react-doc server of the doc page while it runs (dmt_impl_doc_page.md#serving-it)
```

- A project may say a **role** (`role: check-input`): the input workspace of Migration check input, a project of its own in a folder of its own, opened by that tool alone and never as the workspace of the others ([chk_impl_input.md](chk_impl_input.md#the-input-workspace)).
- A project is found the way git finds a repository: the folder named (`--project`, the `project` parameter of an api), else the current folder or the nearest one above holding `dmt-project.yaml`.
- The doc page is a folder of the project (`docPage`, `./doc` by default), not the project itself: the project holds run data written many times a second (journals, outcomes), which the file watcher of react-doc has no reason to see.

## The workspace object

**Every resource of a workspace is data items of one frontend object** of its doc page, of the type `db-migration.workspace` ([dmt_core.md](dmt_core.md#where-it-is-kept)), named in the project file (`workspaceObject`; found again by its type when the line is lost) and made by the first write. `dmt/core/workspace_object.py` (`WorkspaceObject`, `project.workspace`) reads and writes it over `dmt/schema/frontend_object_write.py`; in Rust `rust-core/src/workspace.rs` (`Workspace`), over react-doc's Rust core, placing each item and wording each version as python does (a data folder of an example instance keeps a list of its own: `list_ensure` of the core):

| | |
| --- | --- |
| `records(kind)`, `record(key)`, `data(key)`, `data_of_version(key, version)`, `version_list(key)` | read: the records of its item lists, the head of an item (parsed once per process while its file stays), a version |
| `put(kind, key, data, partition?, lang, name, pathList, note)` | an item made (in the data folder named, else `real`) or a new version when its text changed; **every write passes the rule of the data folders** (`isolation_check`: [dmt_impl_example.md](dmt_impl_example.md#isolation)) |
| `remove(key)`, `remove_prefix(prefix)` | off its list, marked deleted (its files stay, as the asset layer deletes); a resource and what lies under its key at once (a plan with its draft and its scopes) |
| `folder_of(key)`, `is_example(key)`, `record_of_path(path)` | the data folder of an item, whether it is an example, the record a path names |
| `folder_clear(folder)`, `folder_dir(folder)`, `example_folder_list()` | the data folder of an example instance taken away whole, its items gone from the disk (whatever was changed in it); where a data folder lies; the instance folders on the disk |
| `metadata`, `metadata_set(patch)` | the entry's own record: summaries of the readings of each database (`databaseById`) |

- **The key of a resource is its id**; what it holds lies under it (`{db}.canvas.{id}`, `{plan}.scope.{s}`, `{exec}.frozen`), so a key is unique in the object and a relation is a key.
- **The data folder of an item is where its record lies**: the partition `real`, the folder of a file opened as External inside the partition `external` (`external/{id}`: [dmt_impl_file.md](dmt_impl_file.md#external)), or the folder of an example instance inside the partition `example` (`example/small-1`, with an item list of its own: react-doc records an asset in the nearest list above it). In this tool **the partition of a record means that folder** (`records()`, `record()`: `partition`), so whatever is made from a resource is written into the same folder (`put(…, partition=self.partition)`: the readings of a database, the draft and the scopes of a plan, the execution of a plan and the plan it froze), and its run data into `run/{folder}/`. An item never leaves its folder, so the folder is the mark of an example: of which type and which instance, whatever became of the item ([dmt_impl_example.md](dmt_impl_example.md#types-and-instances)).
- **What is answered says it**: `partition` (the data folder), `isExample`, and of an example `example: { instance, type, number }` (`folder_describe` of `dmt/core/resource.py`, `rust-core/src/workspace.rs`); a node of the graph `isExample` and `exampleInstance`.
- **A new resource lies in the data folder of what it names** (`folder_for` of `dmt/core/isolation.py`, `rust-core/src/isolation.rs`): a pool of an example database, a migration plan of two databases of one instance, a diagram explaining an example resource go into the instance; a resource naming nothing goes into `real`. The example builds its own resources into its folder (`partition` given to a store); the apis take no folder and no `isExample`: nobody makes a resource into an example by hand.
- **Read again when changed elsewhere**: an instance remembers the times of the item lists and the entry it read, and reads the object again when another process or instance wrote since. Whether one did is looked at when this process began a write (`write_count` of `frontend_object_write`, moved by `write_guard`: at once), and for another process once in a while (`SIGNATURE_CHECK_SECOND`), never at every use: a call of the apis asks for the object hundreds of times, and looking is a scan of its folders.
- **What a call costs is what it parses, so a file is parsed once as it stands.** The workspace is many small files (the entry of the object, the meta of every item, the document of every plan) that every call reads again: `fileio.yaml_read` keeps what it parsed by the file's time, size and identity (a file written again is another file: `text_write_atomic` renames a new one over it) and answers a copy, with the parser of libyaml where the yaml package has it; the heads of items (`item_data_read`, shared, never changed by a reader) are kept by how much they hold, so the many small ones stay beside the few large readings. A page that changed something reads again what it shows, and nothing else first: reading a migration check plan went from 170 ms to 20 ms on the example, and a refresh of the app (a dozen calls) with it.
- The stores of the resources (`dmt/core/resource.py`: databases, connections, pools) keep the interface they had over files: `ResourceItems(project, kind)` with `id_list`, `read`, `find`, `write`, `remove`; in Rust `rust-core/src/resource.rs` (`Store`: the connections and pools whole, of the databases what those need).

## The resources as a graph

**Every resource of a project has a path**, the path of what holds it is its parent, and it may use other resources. `project/graph` (`dmt/core/graph.py`, `dmt graph`) answers all of it at once; the path system of the app is this one ([The path system](dmt_impl_ui.md#the-path-system)), and its side panel and overview are drawn from this answer alone.

```text
/                                   the overview: everything (the project itself is not a node)
/api, /api/{id}                     the API systems: built in
/connection, /connection/{id}       a kind of many has a collection, which holds its resources
/pool, /pool/{id}                   the pools: their kind stands under the connections (its parent)
/database, /database/{id}
/database/{id}/canvas/{id}          a database holds its canvases,
/database/{id}/scope/{id}           its scopes (dmt_core_scope.md),
/database/{id}/order/{id}           and the migration orders computed for it
/mig-plan, /mig-plan/{id}           the migration plans (with their scopes: /mig-plan/{id}/scope/{id})
/mig-exec, /mig-exec/{id}           the migration executions (a report under each once it is over: /mig-exec/{id}/report)
/mig-report, /mig-report/{key}      the migration execution reports read from files
/diagram, /diagram/{id}             the diagrams

node   { path, parent, kind, label, text, status?, isCollection?, isExample?, exampleInstance?, state?,
         hasTree?, isTree?, treeKey? }       a kind drawn as a tree of folders and files in the side panel
                                             (the connections, the pools), what stands in it and its key
                                             there (dmt_impl_ui_side.md#the-tree-of-a-kind); a connection
                                             says its rank, a pool its connectionList and database
edge   { source, target, label }: source uses target
         a database its API system (speaks) and its connections (reached through; also reached through),
         a pool its database (connections to) and its connections (account), a migration plan the
         databases of its parameters (source, target), an execution what is bound to it (source through,
         target through), a diagram what it explains (explains). An execution has no edge to its plan:
         it froze it, and says where it came from without following it
```

**Every tool has a graph of its own in this one form**, with a root of its own; `project/graph` is the migration's and holds nothing of the others. The migration check: `check/graph`, `/check/…` ([As resources](chk_impl.md#as-resources)); the queries kept by the SQL to FetchXML tool: `sql2fetchxml/graph`, `/sql2fetchxml/…` ([As resources](s2f_impl_query.md#as-resources)).

**The base resources are common to the tools working on databases**: the API systems, the connections and pools, the databases with their canvases, with the edges among them. `base_graph(project, root)` answers them as nodes standing under the root of a tool, at the same paths in each (`/database/{id}`): `project_graph` puts them under `/`, `check_graph` under `/check`. A resource of one tool may use a resource of another (a migration check plan the migration plan it takes its rules from: `rules from`): the edge is in the graph of the first, and whoever holds both graphs draws it.

An example says so (`isExample`, and the instance it is of: `exampleInstance`): the app leaves it out of every drawing of the resources when the config hides the examples ([dmt_core_config.md](dmt_core_config.md#the-keys)). An edge that is one of many of a kind says so (`isMany`: the accounts of a pool), for a drawing of everything to leave out. `status` is the state of the thing where it has one (an execution's, a plan's worst problem; `pending` for a database nothing was read from); an API system says it is built in (`isBuiltIn`) and whether a driver speaks it. A new kind of resource adds its nodes and edges here, and is then in the path bar, the side panel and the overview without more.

## Data folders

**The resources of a workspace are kept in its data folders: folders of its workspace object**, read together (`data/folder/list`, `dmt/core/data_folder.py`; in the app, *Settings › Data folders*):

| data folder | where | |
| --- | --- | --- |
| Your data | the partition `real` | what a person makes: new resources go there |
| an example instance | `example/{instance}` of the partition `example` | managed by the tool: an instance of a type of example, added, reset, removed whole, its files in `example/{instance}/` of the workspace ([dmt_impl_example.md](dmt_impl_example.md)) |
| a file opened as External | `external/{id}` of the partition `external` | the items of a file while it is open, the file staying the truth: saved into it, read again from it, taken away whole when it is closed ([dmt_impl_file.md](dmt_impl_file.md#external)) |

The answer says of each where it lies, how many resources it holds, whether the tool manages it, whether new resources go there, and of an example its instance (type, number, when it was made) and whether the examples are hidden. **The workspace is the folder holding them**, with what is never a resource (secrets, run data, messages): a person works in one at a time, every tool in the same one, and switches to another (`project/open`; in the app, *Use another workspace…*, listing the workspaces it knows: `home/get`). More data folders of one's own (a partition bound to a shared place, read beside one's own) are for later ([dmt_impl_TODO.md](dmt_impl_TODO.md)).

## Renaming

**Every resource a person named is renamed the same way, by its path**: `resource/rename { path, name }` (`dmt/core/resource_rename.py`; `dmt rename PATH NAME`; in the app, the pencil beside the name on its page). A name is for people: the id and the path stay, so nothing naming the resource has to follow; the name is a new version of its item (and the name of its record). Every kind a person makes is renamed so: a connection, a database, a pool, a canvas, a scope, a migration order, a migration plan (and a table of it), a migration execution, a diagram, a migration check plan (and a table of it) and execution; a query and a group of the SQL to FetchXML tool are renamed the same way, by their paths. What is not renamed says why: an API system is built in.

## The data folder

What the tool keeps for whoever uses it on a machine, outside any project (`dmt/core/home.py`; in Rust `rust-core/src/home.rs`, `project.rs`): `DMT_DATA_DIR`, else `~/.config/dmt`.

```text
{data}/
  recent.yaml       the projects opened last; the first is the one the app opens when it starts
  project/{slug}/   the projects made without naming a folder
  app-state.json    what the app keeps for itself (the python it found)
  config.yaml       the settings of the machine; ui-state.json: the shape the app was left in (dmt_impl_config.md)
  instance/         the windows working on it now, and the one that may write (dmt_impl_config.md#several-windows-on-one-data-folder)
```

`project/init` and `example/create` (a new workspace holding an example instance: the command line) take a folder, or none: then the project is made in `project/` of the data folder, in a folder named after it (`example`, `example-2` ... for the example). `home/get` answers the data folder and its projects: those opened last, the latest first, then those standing in `project/` that were never opened. `home/workspace` answers the one to work in, so that a client never starts by asking for one: the project opened last, else the first standing in the data folder, else a new one made there, in `project/workspace` of it. The app sets `DMT_DATA_DIR` to a folder a new build never replaces ([The data folder](dmt_impl_ui.md#the-data-folder)).

## What git keeps

The `.gitignore` written by `project/init`:

| | |
| --- | --- |
| `secret/` | always: the secrets of the connections |
| `*.tmp`, `*.lock` | what a write or a run leaves while it works |
| `**/.doc-page/object-frontend/*/item/real/`, `…/item/local/` | the partition `real` of the workspace object (what a person made: real names, real readings) and the local config layers |
| `run/real/` | the runs of real executions: real records, real conflicts |
| `.legacy/`, `export/` | what the layout before left, the files actions made |
| `plugin/` | what the plugins keep: a person's queries, comparisons and results |
| `**/.doc-page/object-frontend/*/item/external/`, `external/` | the items of the files opened as External and which are open: the files are the truth, wherever they lie (a workspace made before has the lines added by hand) |

Everything else (the example instances, the shared config layers, the doc page) is meant to be kept. The partition `real` holds its items and the item list naming them, so a clone without it has a workspace that simply lacks them.

## The layout before

A project of the layout before the workspace object (each resource a yaml file of its own in `database/`, `connection/`, `pool/`; the readings of a database a frontend object per database; plans and executions of another model in `plan/`, `execution/`) is **adopted when it is opened** (`dmt/core/legacy_adopt.py`): the connections, databases and pools become items of your data (`side`, `schemaDb`, `object` of a database dropped; what the example of then made, saying `isExample`, is not adopted: an example is added anew, of a type), the items of each database's object move into the workspace object under its key with every version, that object is marked deleted, and the folders are moved to `.legacy/{time}/`. Plans and executions of the model before are not adopted. The migration object of the model before (a frontend object of `db-migration.project-real`, a migration type of cloud-dev-vis) is left in the doc page, read by nothing; its scenes can be imported as a diagram ([dmt_core_diagram.md](dmt_core_diagram.md)).

## The apis

`project/init { dir?, name, description, isDocPage }` (the project file, the `.gitignore`, and the doc page through react-doc), `project/get`, `project/update`, `project/open { dir }`, `project/graph`, `resource/rename { path, name }`, `home/get`, `home/workspace`, `project/recent/list` (the last projects opened), `project/forget { dir }` (off that list; its folder is left as it is). The data folders: `data/folder/list`; the examples: `example/list` (the types, the instances), `example/add { type, isWebApi? }`, `example/reset { instance }`, `example/remove { instance }`, `example/create { dir?, type?, isWebApi? }` (a new workspace holding an instance).
