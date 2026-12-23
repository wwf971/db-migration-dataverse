<!-- The plugin mechanism: a plugin as a template of a small tool of its own, an instance of it as a folder of data of its own, a host as the tool an instance is shown in; what a plugin asks of its host and how that is tolerated when it is gone; results (what a plugin did, kept with what was run, frozen); the plugins in the graph of their host and in the app; the apis; how a plugin is added and how a tool takes plugins in. The plugins there are: dmt_impl_plugin_query.md, dmt_impl_plugin_table_compare.md. The earlier, lighter thing called a plugin (an action in a slot of a page): dmt_impl_api.md#plugins. Parent document: dmt_core.md -->

# Plugins

> **This is the mechanism as it is built.** The design that replaces it (a plugin as a kind of resource in `plugins/{id}/`, in python, Rust or both, its instance the workspace's, its actions and items declared) is [dmt_core_resource.md](dmt_core_resource.md), being built ([its Status](dmt_core_resource.md#status)): *Query* and *Table comparison* are still plugins of this mechanism, and this document goes when they are moved.

**A plugin is a small tool of its own that a tool holds.** It is written once, as a template; a tool that takes it in gets an **instance** of it, which keeps everything it keeps in **a folder of its own** and works apart from everything else. What it needs from outside (a database to ask) it does not own: it names it, and goes on when it is gone. So the same plugin is loaded by any tool, and a tool by any number of them, with nothing to wire but a line saying so.

```text
plugin (a template)                  instance (a copy)                       host (a tool)
  declared once: PluginDeclare         a folder, and nothing else:             holds instances, shows each in a
  its code a folder of its own:          {workspace}/plugin/{host}/{instance}/  panel under {root}/plugin/{instance}
    backend/dmt/plugins/{plugin}/        plugin-instance.yaml                  answers what a plugin asks for
    app/frontend/src/plugins/{plugin}/   …what the plugin keeps                (a database), by type
          │                                    ▲                                     │
          └── instantiated ────────────────────┘◀──── named in its path, its apis ───┘
                 as many times as wanted: two instances never meet
```

| concept | what it is | where |
| --- | --- | --- |
| **plugin** | a template: an id, its words, what it asks of a host, the functions the mechanism calls of it | [A plugin](#a-plugin) |
| **instance** | one copy of a plugin: a folder holding everything it keeps | [An instance](#an-instance) |
| **host** | a tool holding instances: its root in the path system, the plugins it offers, one instance of each or several | [A host](#a-host) |
| **reference** | what a plugin keeps of something that is not its own: an id with the name it had | [What a plugin asks of its host](#what-a-plugin-asks-of-its-host) |
| **result** | what a plugin did, kept: what was run, frozen, and the rows it answered | [A result](#a-result) |

| plugin | what it is for | document |
| --- | --- | --- |
| `query` (Query) | a database asked directly, in SQL or in FetchXML; queries kept, what one answered kept and written as Excel | [dmt_impl_plugin_query.md](dmt_impl_plugin_query.md) |
| `table-compare` (Table comparison) | two tables compared row by row: rows in one alone, the same, different; comparisons kept, what one found kept and written as Excel | [dmt_impl_plugin_table_compare.md](dmt_impl_plugin_table_compare.md) |

| part | where |
| --- | --- |
| a plugin declared, a host declared | `backend/dmt/plugins/plugin_core.py` |
| instances as folders; things of a kind as files (`YamlFolder`) | `plugin_instance.py` |
| what a plugin asks of its host: references, a database reached | `plugin_resource.py` |
| results: a run beside the call, rows read by page | `plugin_result.py` |
| the plugins in the graph of their host, renaming by path | `plugin_graph.py` |
| the apis of the mechanism | `plugin_api.py` |
| the app: the route, the panels by plugin, the list of the plugins | `app/frontend/src/plugins/plugin-host.jsx`, `plugin-act.js` |

**Two things are called a plugin in this repository.** This document is about the plugin of the mechanism (Query, Table comparison). The other is the plugin of the framework that replaces it ([dmt_core_resource.md](dmt_core_resource.md): a kind of resource in `plugins/{id}/`, one instance a workspace, asked through the one api): Migration order planning, ER diagram visualization and Option set listing are such plugins since 2026-12-15 (they were actions added to a menu of a page, with apis of their own), and the plugins of the mechanism move onto it next.

## Principles

**1. A plugin is a template; an instance is a folder.** Nothing of a plugin is kept outside the folder of its instance, and nothing in that folder belongs to anything else. Removing the folder removes the instance whole; copying it elsewhere copies it whole.

**2. Instances never meet.** No instance names another, of the same plugin or of another one. Two instances of one plugin in one workspace, or one in each of two tools, change nothing of each other.

**3. No strong dependency.** What a plugin takes from its host is asked for by type, kept as a reference (an id with the name the thing had), and resolved each time it is used. A reference that finds nothing is an abnormality, never an error ([Depend by name](dmt_core_principle.md#the-model)): what the plugin keeps is shown as it was, the reference says it finds nothing, and only what cannot do without it (a run) is refused, in words, until another is chosen.

**4. A plugin knows no host.** It imports nothing of the tool it is shown in. It may use any general code of the project (the translation of sql2fetchxml, the check actions, the Excel utilities); what is of a host it gets through the mechanism alone.

**5. A host knows no plugin.** A tool says which plugins it offers, by id, and adds their nodes to its graph by one call. It has no code for any of them: their paths, their panels, their apis, their renaming are found by the mechanism.

**6. What is run is frozen.** A result holds what was run as it was then, and follows nothing: the query or the comparison changed or removed afterwards changes nothing of a result ([Freeze what is run](dmt_core_principle.md#the-model)).

## A plugin

**A plugin is declared once, by its own package** (`PluginDeclare`, registered by `plugin_register` when the package is imported; the packages are imported by `plugin_load` of `dmt/plugins/__init__.py`):

| | |
| --- | --- |
| `id` | lowercase letters, digits, `-`: the folder of an instance of a host of one instance is named by it |
| `label`, `what`, `icon` | how a person names it, a sentence saying what it is for, a word of the icon nodes |
| `version` | of what its instances keep; an instance says the version that wrote it |
| `needList` | what it asks of its host: `[{ type, what }]`, `type` one of `NEED_TYPE_LIST` (`database`). Asked, never required |
| `graph(instance, path)` | what it holds, as nodes and edges under its own node |
| `rename(instance, partList, name)` | a thing of it given another name, by the rest of its path |
| `summary(instance)` | a few words under its name (*3 queries*) |
| `item_list` | the kinds of thing it keeps that a person makes, names and hands on ([The things of a plugin](#the-things-of-a-plugin)) |

Its code is a folder of its own on each side, `backend/dmt/plugins/{plugin}/` and `app/frontend/src/plugins/{plugin}/`, and its document is `doc/dmt_impl_plugin_{plugin}.md`.

## The things of a plugin

**What a plugin keeps that a person makes and names is declared, and the host then lists it, removes it and carries it as a file with no code of its own** (`PluginItemKind` of `plugin_core.py`, `plugin_item.py`): a query of *Query*, a comparison of *Table comparison*. What a run left (a result) is no such thing.

| | |
| --- | --- |
| `what` | its word in paths and ids (`query`): one stands at `{plugin path}/{what}/{id}`, and is of the kind `{plugin}.{what}` |
| `label`, `label_many`, `label_new` | how a person names one, many, and making one |
| `folder(instance)` | the `YamlFolder` holding them: a thing is one YAML file, **the very text a file of it carries** |
| `remove(instance, id)` | one removed with what goes with it (the result of its last run nobody kept); without it, its file alone |
| `summary(data)`, `need(data)` | a few words beside its name; what it names of its host (`[{ type, id, name }]`: its database) |
| `file_format` | the format a file of it says (`dmt.plugin-query/1`, what its folder writes into each): **a file of it alone, outside a pack, is known by it for what it is** (an export written as YAML files: [dmt_impl_pack.md](dmt_impl_pack.md#a-file-holding-one-thing-alone)) |

- **Listed** (`item_list`, `host_item_list`: `plugin/item/list { host }`), **removed** (`item_remove`: `plugin/item/remove`), **taken as a file** (`item_take`) and **read from one** (`item_put`: its id kept when it is free; one here holding the same left; one here holding something else taken in beside it under an id of its own, replacing it, or left).
- **A host writing files of its own carries them through these**: Migration check input puts a query or a comparison into a pack as it does its own resources, and takes them out of one into its instance of the plugin ([Entries](chk_impl_input.md#entries)). The plugin knows nothing of packs: in the app its pages ask their `ctx` to export and import (`itemExport`, `itemImport`), which a host offers or not ([In the app](#in-the-app)).
- **What it names stays a reference** (`{ type, id, name }`): carried into another workspace, the database is found there by its id or said not found, never refused; a database taken in from the same pack under another key is named by that key.

## An instance

**An instance is a folder of the workspace, and its file says what it is:**

```text
{workspace}/plugin/{host}/{instance}/
  plugin-instance.yaml      { format: dmt.plugin-instance/1, id, plugin, version, name, host, timeCreated }
  {kind}/{id}.yaml          the things of a kind the plugin keeps, one file each (YamlFolder)
  result/{id}/              its results (below)
```

- **The folder is the truth.** An instance is there when its folder holds its file; a list of instances is the folders read.
- **Things a person makes are files** (`YamlFolder`): an id given by the tool, a name a person's, written whole and checked by the plugin's own function; a file written wrongly by hand is listed with why it is not read, never lost.
- **One window writes at a time**, as everything of a workspace ([Several windows](dmt_impl_config.md#several-windows-on-one-data-folder)): every write of an instance asks the lease of its workspace (`write_guard`). Reading never writes.
- **It is not an item of the workspace object.** A plugin is no resource of the tools; its files are its own format, in its own folder, so nothing of the core model has to know a plugin for it to be kept, moved or removed.

## A host

**A tool says it holds plugins by one declaration** (`host_declare(host, root, pluginList, isSingle, projectCheck)`; Migration check input: `dmt/check_input/input_plugin.py`):

| | |
| --- | --- |
| `host` | the id of the tool (`check-input`): the folder of its instances, the `host` of every api of a plugin |
| `root` | its root in the path system; its plugins stand at `{root}/plugin/{instance}` |
| `pluginList` | the plugins it offers, in the order they are listed; one this build lacks is left out |
| `isSingle` | **it holds one instance of each plugin** (below) |
| `projectCheck` | refuses a workspace that is not this tool's (the input workspace alone, for Migration check input) |

**A host of one instance of each plugin names no instance to a person.** The instance of a plugin has the id of the plugin, is there without anything being written (its folder is made by its first write), is never created, and keeps the name of its plugin: a person sees *Query*, not an instance of it. The mechanism still works on instances: every api and every path carries one. A host with `isSingle` false holds as many instances of a plugin as a person makes (`plugin/instance/create`: `{plugin}-1`, `{plugin}-2`, each named), listed in the order they were made; no tool of the app is such a host yet, and the tests are ([Tests](#tests)).

| host | plugins | instances |
| --- | --- | --- |
| Migration check input (`check-input`) | `query`, `table-compare` | one of each: `plugin/check-input/query/`, `plugin/check-input/table-compare/` of the input workspace |
| the Migration check (`check`: `dmt/check/check_plugin.py`; the user, 2026-12-16: the two plugins are listed in the migration check too) | `query`, `table-compare` | one of each: `plugin/check/query/`, `plugin/check/table-compare/` of the workspace of the tools, under `/check/plugin` beside the plugins of the framework; never the instances of Migration check input, which lie in another workspace. Rust: `HOST_LIST` of `rust-check-input/src/plugin.rs`, drawn in `check/graph` through the core's hook `plugin_graph_set` |

## What a plugin asks of its host

**A plugin never holds a resource of its host: it keeps a reference** (`plugin_resource.py`):

```yaml
database: { type: database, id: hou1m82azg, name: S1 Legacy }     # the id finds it; the name is what is said when it does not
```

| | |
| --- | --- |
| `resource_list(project, type)` | what the host has of a type, to choose among |
| `resource_ref(project, type, id)` | a reference as it is written: the id, the name the thing has now |
| `resource_resolve(project, ref)` | the reference held against what is there: found (under its name of now), or not found, with why |
| `database_driver(project, ref)` | the database reached, as a driver ([Drivers](dmt_impl_connection.md#drivers)); refused in words when the reference finds nothing |
| `database_table_by`, `database_table`, `database_choice_by` | the tables and option sets of a database as the tool read them; nothing is read by asking |

- **Resolved each time, never kept resolved.** A database renamed is found under its new name; one removed is said (*S1 Legacy is not here any more: choose another*), and the plugin shows what it keeps of it, unchanged.
- **A reference is no relation of the workspace.** It is not declared to the isolation of the example data ([Example data is isolated](dmt_core.md#example-data-is-isolated)): an example instance removed leaves a reference that finds nothing, which is exactly what a plugin tolerates.
- **A host of another kind answers the same functions.** The hosts are workspaces today, so a database is one of the workspace the call is made on; nothing of a plugin imports the stores of the workspace.

## A result

**What a plugin did is kept as a folder of its instance** (`plugin_result.py`):

```text
{instance}/result/{id}/
  result.yaml               { format, id, name, owner, isKept, state, timeStart, timeEnd, error?, progress?,
                              …what the plugin froze of what was run, and what it counted }
  {set}/{n:06}.jsonl        its rows, a set a kind of row, 200 rows a file: a page is read without what comes before it
```

- **Every run leaves a result; a person keeps the ones worth keeping** (`keep`, with a name). The others are working copies: the latest of each owner (the query, the comparison it was run of) stays until the next run of that owner replaces it (`prune`), and goes with its owner.
- **A run is work beside the call** (`job_start`: a thread of the backend). The call answers the result, `running`; a reader asks for it again until it is `done`, `failed` or `cancelled`, reading how far it is (`progress`) and stopping it (`job_cancel`). `isWait` answers when it is over (the command line, the tests). What a run meets is the state of its result, with why, never an exception of the caller.
- **A result still `running` while no process runs it is said `interrupted`**: the backend was closed while it ran. What it read until then is there.
- **Rows are read by page** (`RowSet.page(offset, limit)`), whatever their number.

## In the graph of its host

**A host adds the nodes of its plugins to its graph by one call** (`plugin_graph(project, host)`), so the path bar, the side panel and renaming draw and serve them as any resource:

| path | kind | |
| --- | --- | --- |
| `{root}/plugin` | `plugin-list` | *Plugins*: the plugins the tool holds |
| `{root}/plugin/{instance}` | `plugin.{plugin}` (`plugin`: one this build lacks) | an instance: its name, what its plugin says of it in a few words |
| `{root}/plugin/{instance}/…` | `plugin.{plugin}.{what}` | what the plugin holds, as its `graph` says: its own to name |

What a plugin says of itself never keeps the rest of the tool from being drawn: a plugin that fails there is a node saying it is not read. A name is changed by its path like any other (`resource/rename` → `plugin_rename` → the plugin's `rename`).

## In the app

**The side panel has *Plugins* under the tool, the plugins under it, and a click on one shows its panel** (the nodes above; `KIND_ORDER` of `graph/side-diagram.js` stands it last).

```text
app/frontend/src/plugins/
  plugin-host.jsx      the route ({root}/plugin…), the panels by plugin (PLUGIN_PANEL), the page listing the plugins
  plugin-act.js        the instance shown (ctx), an api called for it, a workbook exported, what a host does with a thing as a file
  plugin-item.jsx      Export… and Import… of a thing a plugin keeps: buttons asking ctx
  i18n-ja.js           the Japanese of the mechanism, joined with each plugin's
  {plugin}/index.jsx   what the app has for a plugin: { id, label, what, kindBy, View, dialogs, isRenamable }
```

- **A path of a plugin is routed before any tool** (`App.jsx`: `pluginRouteOf`), to the panel of the plugin the instance is of (the node of the graph says it). The panel is given `ctx` (`{ host, instance, path, call(api, param), pathOf(...), go(...), itemExport?, itemImport? }`) and the rest of the path; it calls nothing but the apis of its plugin, through `ctx.call`, which adds `host` and `instance`.
- **A thing a plugin keeps has *Export…* on its page, and the page listing them *Import…*** (`PluginItemExportButton`, `PluginItemImportButton` of `plugin-item.jsx`: [What is handed on says so on its page](dmt_core_principle.md#leading-a-person)). What they do is the host's, said once by the tool (`pluginHostActRegister(host, { itemExport(kind, id, name), itemImport() })`) and reached through `ctx`; a host offering none, the buttons are not drawn.
- **A plugin this build has no panel for is said**, on the page listing the plugins and on its own.
- **A panel is built as every page** ([The app](dmt_core_principle.md#the-app), [Leading a person](dmt_core_principle.md#leading-a-person)): the kit's components, its texts through `t()` with their Japanese in its own `i18n-ja.js`, forms as dialogs, a thing made at once, a draft until saved.
- What a panel remembers is an entry of the remembered shape ([dmt_impl_config.md](dmt_impl_config.md#remembered-state)): `plugin.excelLanguage`, `plugin.pageLimit` are shared by the plugins.

## The apis

| | |
| --- | --- |
| the mechanism | `plugin/list { host }` (the plugins offered, the instances), `plugin/instance/create { host, plugin, name? }`, `/rename { host, instance, name }`, `/remove { host, instance }`, `plugin/resource/list { host, type }`, `/resolve { host, refList }`, `plugin/item/list { host }` (the things of every instance), `plugin/item/remove { host, instance, what, id }` |
| a plugin | `plugin/{plugin}/…`, each taking `host` and `instance` (an instance of another plugin is refused); its own document lists them |

Every answer is `{ code, message, data }` ([Answers](dmt_impl_api.md#answers)).

## Adding a plugin, taking plugins in

| to | do |
| --- | --- |
| **add a plugin** | a package `backend/dmt/plugins/{plugin}/` declaring itself (`plugin_register(PluginDeclare(…))`) and registering its apis `plugin/{plugin}/…`, imported by `plugin_load`; a folder `app/frontend/src/plugins/{plugin}/` exporting its panel, added to `PLUGIN_PANEL` of `plugin-host.jsx` and its Japanese to `plugins/i18n-ja.js`; its document `doc/dmt_impl_plugin_{plugin}.md`, its line in the table above; its tests |
| **let a tool hold plugins** | `host_declare` in a module of the tool, imported with its apis; `plugin_graph(project, host)` added to its graph. The app needs nothing: the route, the side panel and the path bar follow the graph |
| **let a plugin ask for another type** | the type in `NEED_TYPE_LIST`, its list and its finder in `plugin_resource.py`; a plugin asks for it in its `needList` |

## Tests

`backend/tests/test_plugin.py`: a host of one instance has it without writing, its folder made by its first write; two instances of one plugin never meet, one removed whole; things of a kind as files; the plugins in the graph of their host and renamed by path; the apis; a reference named and tolerated when gone; rows read by page; a run leaving a result, kept, replaced, interrupted, failed in words; Migration check input holding one of each. The plugins: `test_plugin_query.py`, `test_plugin_table_compare.py`.
