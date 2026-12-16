<!-- Resources and plugins, the framework: a kind of resource declared once (the items it holds by type, its actions with what each takes and gives, its slots, its special exports); an item and how it says how it came to be; references and what becomes of them (found, changed, gone); slots, and what is found by type with no slot; an action and its execution kept; an item leaving as a file (loaded again) or as a special export (one way, never held); the one api every kind answers; a plugin (a kind in a folder of its own, in python, Rust or both, one instance a workspace); how either main program runs any plugin (in its own process, or as a child process speaking one protocol); the kinds there are and what this replaces; the points still open. The type system under it: types/README.md. The plugin mechanism built before it, which it replaces: dmt_core_plugin.md. What is built of it: its table Status. Parent document: dmt_core.md -->

# Resources and plugins

**Everything a tool keeps and works on is a resource of a kind, and a kind is declared once**: the items it holds and their types, what it does (its actions, each saying what it takes and gives), what it is bound to (its slots), and how its items leave it. A **plugin** is a kind living in a folder of its own, written in python, in Rust or in both, and run by either main program. The tools are built of them.

> **Status: being built, the python side first.** The framework and the first three plugins are built, and **they are the only way**: the app asks them through the one api, and the apis, the requests of Activity and the modules they replace are gone. What is built is said in [Status](#status), and this line goes when the table there is all *built*. The Rust side follows the python side ([dmt_impl_rust.md](dmt_impl_rust.md#what-python-is-ahead-by)).

```text
type ──────────── what an item is: format, check, versions, the types inside it      (types/README.md)
  ▲ of
item ──────────── a piece of data a resource holds, with an id
  │                says how it came to be: the execution that made it, or the file it was loaded from
  │ held by
resource ──────── of a kind (a database, a migration plan, Migration order planning)
  │  slots         other resources it is bound to, by name and type
  │  actions       takes items of a type ──▶ gives items of a type, held in the resource
  │    └ execution   one run, kept: what it took and gave, by id, never a copy
  │  leaves as     a file (loaded again as the same item)  |  a special export (for people, one way, never held)
  ▼ used by
tool ──────────── Migration, Migration check, Migration check input, SQL to FetchXML
```

| concept | what it is | where |
| --- | --- | --- |
| **kind** | what a resource is, declared once: its items, actions, slots, special exports | [A kind](#a-kind) |
| **resource** | one thing of a kind: a database, a plan, the instance of a plugin | [A kind](#a-kind) |
| **plugin** | a kind in a folder of its own (`plugins/{id}/`), in python, Rust or both; one instance a workspace | [A plugin](#a-plugin) |
| **item** | a piece of data a resource holds, of a type, with an id, saying how it came to be | [An item](#an-item) |
| **type** | what an item is: its format, its check, its versions, what it is made of | `types/README.md` |
| **reference** | how one thing names another: by id and name, held against what is there each time | [References](#references) |
| **slot** | another resource a resource is bound to | [Slots, and what is found by type](#slots-and-what-is-found-by-type) |
| **found by type** | what an action takes is chosen among every item of the type asked for, whoever holds it | [Slots, and what is found by type](#slots-and-what-is-found-by-type) |
| **action** | what a resource does: inputs of a type in, outputs of a type out | [An action](#an-action) |
| **execution** | one run of an action, kept by the resource | [An execution](#an-execution) |
| **file** | an item written so that it is loaded again as the same item | [A file, a special export](#a-file-a-special-export) |
| **special export** | an item written for people (an Excel workbook, an HTML page): one way, never held | [A file, a special export](#a-file-a-special-export) |
| **tool** | a part of the app a person works in, built of resources and plugins | [dmt_impl_ui.md](dmt_impl_ui.md#the-tools) |

What each resource and plugin of the tool is in these words (its actions, its items, its exports, the tools using it) is a figure of the doc page of the tool: `@react-doc-apps/db-migration-doc`, the Console, folder 詳細設計, `resource-plugin-inventory`.

## Principles

They add to the principles of the tool ([dmt_core_principle.md](dmt_core_principle.md)), and are those of the model said for every kind at once.

**1. A kind is declared once, in a file.** The items it holds, its actions with what each takes and gives, its slots, its special exports: one declaration beside its code, read by python and by Rust. What a list, a file, the isolation of the example data or a graph needs to know of a kind is read from it, never said again elsewhere.

**2. A resource keeps its own data.** Each kind stores what it holds its own way, in its own place: the resources of the core in the workspace object, a plugin in its folder of the workspace. The framework stores nothing for them; it says what a kind answers ([One api](#one-api)).

**3. An item says how it came to be.** The execution that made it, or the file it was loaded from, by id. It still says so when that is gone: the item stays, and says its origin is gone.

**4. Name, never copy; tolerate what is gone.** An execution names what it took and gave by id (of a document kept in versions, its version too). A reference is held against what is there each time it is read: found, changed, or gone, said in words and never an error ([Depend by name](dmt_core_principle.md#the-model)).

**5. What an action takes is found by type.** An action asks for a type, and takes any item of it, whoever holds it: a table scan result of any database of the workspace, or one loaded from a file. A slot is for what a resource is bound to for good, not for finding inputs.

**6. A file is loaded again; a special export is not.** An item written as a file comes back as the same item, so what is loaded is held, says its file, and **is removed whenever asked**. A special export is for people: it is never loaded again, so it is never held; it is an export of an item some resource holds, and says which.

**7. A plugin is named by what it does.** *ER diagram visualization*, *Migration order planning*: never by a format it writes. A format is one of its special exports, and may be joined by another.

**8. Either main program runs any plugin.** A plugin written in one language is used by the main program of the other, through one protocol; nothing of a plugin depends on which program holds it.

**9. A plugin knows no tool, and a tool knows no plugin.** A plugin imports nothing of a tool; a tool names no plugin in its code. What a plugin needs of others it is handed; what a page offers of plugins is read from their declarations.

## A kind

**A kind is declared in one file** (`format: dmt.kind/1`): `plugin.yaml` of a plugin's folder, `backend/dmt/kind/core/{kind}.yaml` for a kind of the core. The types it provides are declared beside it (`type/`, as `types/README.md` says).

```yaml
# plugins/mig-order-planning/plugin.yaml
format: dmt.kind/1
id: mig-order-planning
label: Migration order planning
what: the order the tables of a database can be migrated in, told from their lookups
version: 1
isPlugin: true
typeDir: type                         # the types it declares: dmt.table-order/1
holdList:                             # the items it holds, by type
  - { type: dmt.table-order/1, label: Migration order, node: order, isLoadable: true }
  - { type: dmt.table-scan/1, label: Table scan result, isLoadable: true, isLoadedOnly: true }
slotList: []
actionList:
  - id: plan
    label: Plan the order
    inputList:
      - { name: scan, type: dmt.table-scan/1, isMany: true }       # several are joined: a table as it was read last
      - { name: scope, type: dmt.table-scope/1, isOptional: true }
    paramSchema: { type: object, properties: { name: { type: string }, groupList: { type: array } } }
    outputList:
      - { name: order, type: dmt.table-order/1 }
exportList:
  - id: workbook
    label: Excel workbook
    of: dmt.table-order/1
    gives: { extension: .xlsx }
    paramSchema: { type: object, properties: { language: { enum: [en, ja] }, pictureList: { type: array } } }
beforeList:                           # what a file written before this kind was made carries of it
  - { of: database, part: ".table-order.*", type: dmt.table-order/1 }
implement:
  python: { path: python, module: mig_order_planning }
```

| key | |
| --- | --- |
| `id`, `label`, `what`, `version` | its id (lowercase words joined by hyphens; `mig` and `check` as everywhere in the tool), how a person names it, a sentence saying what it is for, the version of what its resources keep |
| `isPlugin` | a plugin: its resources are instances, one a workspace ([A plugin](#a-plugin)) |
| `typeDir` | the folder of the types it declares |
| `holdList` | the types of item it holds (`label`, `labelMany`). `isLoadable`: it takes one in: loaded from a file, or copied from another resource ([Taking in](#taking-in-from-a-file-or-from-another-resource)). `isLoadedOnly`: it holds one only when it was loaded (it provides none itself). `isVersioned`: an item of it is a document a person works on and saves, kept in versions (a plan). `node`: its word in paths: an item of it has a page of its own and is a node of the graph of a tool, at `{the plugin}/{node}/{item}` ([In the app](#in-the-app)) |
| `slotList` | `[{ name, kind, isMany?, isOptional?, what }]`: the resources it is bound to |
| `actionList` | its actions ([An action](#an-action)) |
| `exportList` | its special exports ([A file, a special export](#a-file-a-special-export)) |
| `beforeList` | `[{ of, part, type }]`: what a file written before this kind was made carries of it (a part of the file of another kind), loaded as an item of this kind ([What was there before](#what-was-there-before)) |
| `implement` | where its code is, by language; an action or an export may say its own (`implement: { python: … }`) when only a part of the kind is written in a language |

**A resource is one thing of a kind**, named everywhere as `{ kind, id, name }`. A kind of the core has as many as a person makes (databases, plans); a plugin has one instance a workspace.

## An item

**An item is a piece of data a resource holds: of a type, with an id the tool gives it, and a record saying how it came to be** (`format: dmt.item/1`):

```yaml
id: hq3k9x2m1a                       # given by the tool, never typed
type: dmt.table-order/1
name: Facility, 36 tables            # a person's
time: 2026-12-15T10:02:11+09:00
origin:
  by: execution                      # execution | file | person | copy | before
  execution: hq3k9wz77c              # by execution: the run that made it, and which output
  output: order
```

| `origin.by` | says | |
| --- | --- | --- |
| `execution` | the execution of its own resource that gave it: `execution`, `output` | the execution names what it took |
| `file` | the file it was loaded from: `file: { name, hash, time }`, and of a pack `pack: { name, packHash, isLocked }` | a loaded item |
| `person` | a person made it here | a plan, a query |
| `copy` | the item it was copied from: `from: {reference}` (localized, duplicated, taken in) | said, never followed |
| `before` | it was there before origins were kept | nothing more is known |

- **The origin is said, never followed.** No link breaks when what it names is removed: `item/get` holds it against what is there and answers `isOriginThere`. An item whose execution was removed, or whose file is long gone, is the same item.
- **What an action gives is an item of its own, never a version of another.** Each scan of a database gives a scan result of its own, listed with the others of the database, each saying the scan that made it; none replaces the one before, and one is removed when it is no longer wanted. **Versions are for a document a person works on and saves** (a plan, a canvas a person draws: [A document in versions](dmt_core_plan.md#a-document-in-versions)), whose versions a person makes; a reference to such a document names the version.
- **Where the record lies is the kind's** (principle 2): beside the data in a plugin's folder, with the item in the workspace object for a kind of the core.
- **The record says a few things of the data beside its name**, as the kind gives them when the item is held (`Resource.item_digest`): `summary` (a few figures: the counts of an order, what it was planned from), `text` (a few words) and `status` (a state). A list of items, what is found by type and the graph of a tool draw them without reading any data, the same whichever program holds the plugin.
- **What was loaded from a file is removed whenever asked** (`item/remove`). Nothing made from it is touched: an execution that took it says it is gone.

## References

**One thing names another by a reference, written by the tool with the name the thing had:**

```yaml
{ kind: database, id: ho94m82azg, name: S1 Legacy }                                           # a resource
{ resource: { kind: database, id: ho94m82azg, name: S1 Legacy }, item: hq3k…, type: dmt.table-scan/1,
  name: "Scan: every table, 12-14 10:02", hash: 9a6d…, part: /schema }                        # an item, a part of it
                                                                                              # (version: of an item kept in versions, the one named,
                                                                                              #  in place of hash: a version is never written again)
```

| held against what is there | |
| --- | --- |
| `found` | there, as it was (the same hash, where one was written) |
| `changed` | there, with another content than was named (an item written since) |
| `gone` | the item, its version or its resource is not there any more |
| `unreached` | its resource is there and does not answer (a plugin whose code this program lacks) |

**Resolved each time, never kept resolved.** A reference that does not find is an abnormality of whoever holds it: shown as it was written, said in words (*S1 Legacy is not here any more*), and only what cannot do without it is refused, until another is chosen. This is the model of the plans ([Dependencies](dmt_core_plan.md#dependencies)) and of the plugins built before ([dmt_core_plugin.md](dmt_core_plugin.md#what-a-plugin-asks-of-its-host)), said once for every kind.

## Slots, and what is found by type

**A slot is another resource a resource is bound to**: the connections of a database, the database of a pool, the two databases of a migration plan (its parameters), the database a query is asked of. Declared by name and kind, kept as a reference, bound to another at any time, tolerated when gone.

**An input of an action needs no slot: it is found by type.** `item/find { type }` answers every item of the workspace that is of the type asked for, or serves for it (an older version it reads, a part of a larger item, a narrowed type: `types/README.md#given-where-asked`), whoever holds it:

```text
item/find { type: dmt.table-scan/1 }
  ├ database S1 Legacy          Scan: every table, 12-14 10:02       made by a scan
  ├ database S1 Legacy          Scan: every table, 12-09 18:40       made by a scan
  ├ database S1 Cloud           Scan: custom tables, 12-12 09:15     made by a scan
  └ Migration order planning    legacy-2026-12.zip                   loaded from a file
```

- Each candidate says its holder, its name, when it was made, how it came to be, how it serves (the same type, a part at a place, an upgrade), what its record says of it (`summary`), and **the versions a reference may name beside its head** when it is kept in versions (`versionList: [{ version, time, isHead, … }]`: a scan result is still a version of the item of its scan, until each scan is an item of its own; of the option sets, each version with what it was scanned with).
- **A resource bound by a slot only puts its items first**; it never hides the others.
- The example data keeps its rule ([Example data is isolated](dmt_core.md#example-data-is-isolated)): what a reference of a plugin names is no relation of the workspace, so an example instance removed leaves references that find nothing, which is what they tolerate.

## An action

**An action is what a resource does, declared with what it takes and gives:**

| key | |
| --- | --- |
| `inputList` | `[{ name, type, isOptional?, isMany? }]`: items, each of a type, found by type or held by the resource itself; `isMany`: several of them (the table scan results an order is planned from, joined) |
| `paramSchema` | what else it is told (a name, a language, a choice): plain values, checked by a schema of the type system's language |
| `outputList` | `[{ name, type }]`: items it gives, **held in the resource**, each saying the execution that made it |
| `isRecorded` | `false`: an answer asked while a person works and changing nothing (a translation as it is typed, a proposal), of which no execution is kept. Else every run is kept |

- **The framework resolves the inputs and hands them over**: the action is given the data of each (or a file of it), with its reference. An action never reads another resource's store, and so runs the same in a child process ([Either main program runs any plugin](#either-main-program-runs-any-plugin)).
- **An output is checked against its type before it is held**; one that does not hold fails the execution in words.
- **What is computed whenever it is read is no action** (the active reading of a database, what a plan compiles to, a report at a moment): a function of what is kept, answered with it ([dmt_core_principle.md](dmt_core_principle.md#the-model)).
- A run that takes long is work beside the call: the call answers the execution, `running`, and a reader asks for it again ([An execution](#an-execution)).

## An execution

**One run of an action, kept by the resource the action is of** (`format: dmt.execution/1`):

```yaml
id: hq3k9wz77c
action: plan
kindVersion: 1
stateList:                           # its state as its history: the latest is its state now
  - { state: running, time: 2026-12-15T10:02:09+09:00 }
  - { state: done, time: 2026-12-15T10:02:11+09:00 }
param: { name: "Facility, 36 tables" }
inputList:
  - { name: scan, ref: { resource: { kind: database, id: ho94…, name: S1 Legacy }, item: hq1…, type: dmt.table-scan/1, name: "Scan: every table, 12-14 10:02", hash: 9a6d… } }
  - { name: scope, ref: { resource: { kind: database, id: ho94…, name: S1 Legacy }, item: hq2…, type: dmt.table-scope/1, name: Facility } }
outputList:
  - { name: order, ref: { item: hq3k9x2m1a, type: dmt.table-order/1 } }
summary: { table: 36, level: 5, cycle: 1 }
```

- **It names, never copies.** What it took is read again through its references, each answering `found`, `changed` or `gone` when the execution is read.
- Its states: `running`, `done`, `failed` (with why, in words), `cancelled`, and `interrupted` (found `running` while no process runs it).
- **Removing an execution removes nothing else**: the items it gave stay, and say their origin is gone.
- **Each kind keeps its executions its own way** (principle 2), and answers them through the one api:

| kind | its executions are |
| --- | --- |
| a plugin | files of its instance (`execution/{id}.yaml`) |
| a connection, a pool, a database | the requests of Activity sent to it ([dmt_impl_message.md](dmt_impl_message.md)), each with its reply: the reply says what it gave (the item) |
| a migration plan, a migration check plan | their executions, resources of their own already (`mig-exec`, `check-exec`): the heavy form, with a journal and an outcome a record. Kept as they are |

## A file, a special export

**An item leaves a resource in two ways, and they are never confused:**

| | a file | a special export |
| --- | --- | --- |
| for | the tool: this one elsewhere, another workspace, later | a person: read, filtered, handed on |
| what | the item as its type declares it, with its record | a rendering of it: an Excel workbook, an HTML page, a program |
| comes back | **loaded again as the same item**: held, saying the file it came from | **never**: nothing reads it back |
| held | what is loaded is an item | never held: written where the person says |
| said | by the type (`file`) and the kind (`isLoadable`) | by `exportList` of whoever writes it |

**The file of one item** (`format: dmt.item-file/1`: `{ written, item: { id, type, name, time, origin }, heldBy, data }`, written by `item/file`) is loaded by `item/load` into any resource whose kind loads its type (`isLoadable`); so is its data alone, when it says its format. The item loaded has an id of its own and says the file (`origin.by: file`, with its name, its hash, when), whatever the file said of where it came from before.

<a id="taking-in-from-a-file-or-from-another-resource"></a>

**What a kind takes in comes from a file or from another resource, and is used where it is or copied** (the user, 2026-12-16: an item another resource or plugin holds that an action can take is taken in as one from a file is; both used where it is and copied, built once for every kind by its declaration). A hold saying `isLoadable` declares it, for a plugin and for a kind of the core alike:

| | how | held here | when the original goes |
| --- | --- | --- | --- |
| **used where it is** | an action or a special export takes it by reference, found by type ([Slots, and what is found by type](#slots-and-what-is-found-by-type)) | no: its execution names it | the execution says it is gone |
| **loaded from a file** | `item/load` | yes, saying the file (`origin.by: file`) | there is none to go |
| **copied from another resource** (localized) | `item/copy { resource, item: reference, type?, name? }` | yes, saying what it was copied from (`origin.by: copy`, `from`: the reference, its part and version) | it stays, and says its origin is gone |

- A copy is checked against its type as a file is, and taken as the type the kind takes in that the original serves for (`copy_type_of` of `kind_find.py`: the narrowest that holds; a part when the reference names one); a part taken out says its format, as an item of its own does.
- **The page of a kind taking something in lists, for each such type, what it holds and what other resources hold**, the latter used where they are (`TakenInTable` of `app/frontend/src/kind/KindParts.jsx`): each row with who holds it, how it came to be and when; a row held elsewhere keeps a copy here from its menu, and every row runs from its menu what the kind does with it (*Draw the ER diagram…*, *Plan the order…*, *Export as Excel…*). *Load from a file…* and *Copy from the workspace…* stand at the head of the page (`TakeInButtons`; the form copies several at once). The page of a resource of the core gains the same lists when its kind declares a type it takes in (none does yet).

**A file is an entry of a pack** ([dmt_impl_pack.md](dmt_impl_pack.md)): whatever leaves a workspace is a pack, of one item or many, and may be locked. What this adds: **any item of a type is an entry** (a scan result alone, a migration order), not only the resources of [dmt_impl_file.md](dmt_impl_file.md#what-a-file-holds); and what is loaded says its file (`origin.by: file`) and is removed whenever asked.

**A special export is declared by the kind that writes it, for a type:**

| key | |
| --- | --- |
| `id`, `label` | `workbook`, *Excel workbook* |
| `of` | the type it is an export of |
| `inputList` | what else it is told as items (`[{ name, type, isOptional? }]`: a scope to narrow by), found by type as the inputs of an action |
| `gives` | what it writes: `{ extension, mediaType? }` |
| `paramSchema` | what a person chooses (a language, the columns, a scope to narrow by) |

- **It is an export of an item some resource holds**: one the kind holds itself (a migration order), or one found by type (an option set scan result of a database, written by *Option set listing*). So a kind may hold nothing and only write exports of what others hold.
- **A record of it is kept, never the file** (`format: dmt.export-record/1`): the item (of an item kept in versions, the version), the parameters, when, the name of the file. The records are listed with the plugin (`export/record/list`, *Exports written* on its page); the file is where the person put it: `to` names it (the app: chosen in the dialog of the system), else it is answered as base64 and downloaded (a browser).
- An export that needs what the app drew (the views of a migration order as pictures) takes it as a parameter.

## One api

**Every kind answers the same api, whatever it keeps and however** (python: a class a kind gives; the apis are thin over it):

| api | answers |
| --- | --- |
| `kind/list` | the kinds this program has, each as declared, with the languages it has code in |
| `resource/list { kind? }` | the resources there are: `{ kind, id, name }` |
| `item/list { resource, type? }`, `item/get { resource, item }` | the items a resource holds, each with its record; one, with its origin held against what is there |
| `item/read { resource, item, part? }` | its data, or a part of it |
| `item/find { type }` | [what is found by type](#slots-and-what-is-found-by-type), each with its versions when it is kept in versions |
| `item/load { resource, file \| text }`, `item/copy { resource, item, type?, name? }`, `item/file { resource, item, to? }`, `item/remove { resource, item }`, `item/rename` | loaded from a file; copied from another resource; written as a file; removed; named |
| `action/list { resource }`, `action/run { resource, action, param, input: { name: reference } }` | its actions; one run: the execution |
| `execution/list { resource }`, `execution/get`, `execution/cancel`, `execution/remove` | its executions, each with its references held against what is there |
| `export/list { type? }`, `export/run { resource, export, item, param, input?, to? }`, `export/record/list { resource }` | the special exports there are for a type; one written (into the file `to`, else answered as base64); what was written before |
| `slot/list { resource }`, `slot/bind { resource, slot, to }` | what it is bound to, each resolved; bound to another |

- Every answer is `{ code, message, data }` ([Answers](dmt_impl_api.md#answers)).
- **The apis of a kind's own stay** (`database/*`, `mig-plan/*`, `plugin/query/*`): they say what only that kind has. The one api is what is common, for what works on every kind (finding inputs, a general page, a plugin run from the other program).
- **An api of before is replaced, never kept beside the new one** (the user, 2026-12-15: a clean structure over what was there): what moves into a plugin is asked through the one api and the plugin's own, and the app asks there. The Rust side follows the python side, part by part.

## A plugin

**A plugin is a kind in a folder of its own, and everything of it is there:**

```text
db-migration/plugins/{plugin}/
  plugin.yaml          what it is (dmt.kind/1)
  type/                the types it declares
  python/              its code in python          either, or both: where both are,
  rust/                its code in Rust            they keep the same files and answer the same
  frontend/            its pages of the app
  README.md            its document
```

**It has one instance a workspace, a folder holding everything it keeps:**

```text
{workspace}/plugin/{instance}/         the instance has the id of its plugin
  plugin-instance.yaml                 { format: dmt.plugin-instance/2, id, plugin, version, name, timeCreated }
  item/{id}/item.yaml                  the record of an item (dmt.item/1)
  item/{id}/…                          its data, as its type says (one file, or a folder)
  execution/{id}.yaml                  an execution (dmt.execution/1)
  export/{id}.yaml                     the record of a special export (dmt.export-record/1)
```

- **Plugins are found in `plugins/` beside the backend** (`resources/plugins` of a build); `DMT_PLUGIN_DIR` names other folders instead (several, by the path separator of the system): each folder holding a `plugin.yaml` is one.
- **The instance is the workspace's, not a tool's**: every tool working on databases shows it, under its own root (`{root of the tool}/plugin/{instance}`: `/plugin/…`, `/check/plugin/…`, `/check-input/plugin/…`), as the tools show their plugins already ([In the app](#in-the-app)). What a person made with it in one tool is there in the other.
- **The folder is the truth**: an instance is there once it wrote something; removing the folder removes it whole. One window writes at a time, as everything of a workspace.
- **The files are the framework's formats**, so a plugin with code in both languages keeps the same folder from either, and the framework of each language reads what the other wrote.
- What a thing a plugin keeps is beyond an item (a result read by page: its rows in files beside its record) is its type's to say (`form: folder`).

## Either main program runs any plugin

**A plugin has code in python, in Rust, or in both, and both main programs use it:**

```text
main program (python, or Rust)
  the plugin has code in its language   ──▶  run in its own process: the kind's functions called
  it has not                            ──▶  the plugin's host started as a child process, once, kept while used:
                                               python -m dmt.kind.kind_host --workspace {folder} --kind {plugin id}
                                               (a plugin of Rust: its own executable, `implement.rust.host`,
                                               the same arguments)
                                             and asked over its standard input and output
```

**The protocol is carried as the stdio transport carries the apis** ([Transports](dmt_impl_api.md#transports)): a JSON object a line in, `{ id, name, param }`; one a line out, `{ id, answer }`, the answer `{ code, message, data }`. The first line out says the host is there: `{ "event": "ready", "kind": id }` (`failed`, with why, when it has no code for the plugin).

| the host answers | asked with | data |
| --- | --- | --- |
| `describe` | | the kind as declared, and what of it this host has code for: `{ kind, actionList, exportList }` |
| `item/list`, `item/get`, `item/read` | `{ type? }`, `{ item }` | the items of its instance: `{ itemList }`, `{ item }`, `{ data }` |
| `item/hold` | `{ type, data, name, origin }` | an item held as it is given (a file the main program loaded and checked): `{ item }` |
| `item/of-before` | `{ type, data, said }` | the data of an item as a file written before the kind was made holds it, brought to what the type says now: `{ data }` |
| `item/remove`, `item/rename` | `{ item }`, `{ item, name }` | `{ removed }`, `{ item }` |
| `action/run` | `{ action, param, inputList: [{ name, ref, record, data }] }` | `{ execution }`, or `{ answer }` of an action not recorded |
| `execution/list`, `/get`, `/remove` | `{ execution }` | `{ executionList }`, `{ execution }`, `{ removed }` |
| `export/run` | `{ export, item: { ref, record, data }, param, inputList }` | `{ fileName, mediaType, base64, record, summary? }` |
| `export/record/list` | | `{ recordList }` |

- **The main program hands over what the plugin takes**: it resolves each input (found by type, in whatever holds it: the part asked for taken out, an older version brought up, the condition of a narrowed type held) and gives it with its reference, its record and its data. **A plugin never asks back**, so it needs nothing of the program holding it, and the same host serves python and Rust.
- **The host keeps the folder of its instance itself** ([A plugin](#a-plugin)): the main program asks it for what the plugin holds, and writes nothing there. A host that ended is started again once; what it kept is its folder.
- **The main program stays the one way in**: the app, the command line and another program call the main program's apis ([One api](#one-api)); it answers for the plugins it has in its own language, and carries the rest to their hosts. What it answers is the same either way: an execution names what it took as the main program named it.
- A plugin whose host cannot be started (no python found) is said: its kind is listed with why it cannot run, a reference into it is `unreached`, and everything else works.
- The child keeps the lease of its parent (`DMT_INSTANCE_ID`, as the python child of the Rust backend does today: [dmt_impl_rust.md](dmt_impl_rust.md#passing-on)) and ends with it.

| in python | |
| --- | --- |
| the host: its loop, what it answers | `backend/dmt/kind/kind_host.py` (`host_serve`) |
| a plugin held through its host by the main program | `HostedResource` there: the same questions as any resource, each carried to the child; chosen by `resource_class_of` for a plugin with no code in python and a host of another language, or for the plugins `DMT_KIND_HOSTED` names (ids between commas: the tests, and a check of the protocol) |
| the code of a kind on what was handed over | `action_run_taken`, `export_run_taken` of `kind_resource.py`: what `action_run` and `export_run` call once they resolved the inputs |

**So what is written with a library of one language stays in that language**: the Excel workbooks (openpyxl) and the ER diagram page are python, used by the Rust version of the app through the host, and are not written a second time in Rust. **What the Rust backend has to do to run them is what `HostedResource` does**: start the host, resolve the inputs, carry the calls.

## In the app

- **A plugin has a page in every tool working on databases**, under *Plugins* of the side panel (`{root of the tool}/plugin/{plugin}`: the graph of each tool holds the plugins of the workspace, `backend/dmt/kind/kind_graph.py`), and an item of a held type that says its word in paths a page of its own (`…/{node}/{item}`: a migration order), renamed by its path as every resource (`resource/rename`).
- **A page of the core offers what plugins do with the thing it shows, and names none of them**: a plugin says which places it stands in (`actions`, `sectionList` of its panel: `app/frontend/src/plugins/index.jsx`). On the page of a database: *Export the ER diagram as HTML* beside its scans and *Export as Excel* beside its option sets (entries of a **menu place**), and the section *Migration order* (the orders planned from what the database holds). The place of a menu where entries are added was called a *slot* in the app's code; it is a menu place now, and a slot is a bound resource alone.
- **An input is chosen among what is found by type**, in the form of the action: the items of the databases of the workspace and those loaded, each with who holds it and when it was made, those of the page the form was opened from chosen at first; *Load from a file…* stands with the list (`src/kind/ItemPickField.jsx`: several ticked; `ItemSelectField.jsx`: one, each version of it a choice).
- **The page of a plugin shows what every resource shows the same way** (`src/kind/KindParts.jsx`): what it holds (each item saying how it came to be: made by a run, loaded from a file, copied), of each type it takes in also what other resources hold ([Taking in](#taking-in-from-a-file-or-from-another-resource)), what was done (each execution with what it took and gave, held against what is there: a link, or said gone or changed), and the exports written.
- **An item says where it came from on its page**, and an execution what it took, each as found, changed or gone ([Leading a person](dmt_core_principle.md#leading-a-person)).
- The pages of a plugin are a folder of its own in the app, `app/frontend/src/plugins/{plugin}/` (its panel, its forms, its acts, its Japanese), built as every page.
- **The page of a resource of the core keeps the design made for it, and gains the two general lists** (the user, 2026-12-15): under what the page shows of its own, *What it holds* (its items, each with what it is and how it came to be; one with a page of its own opens it) and *What was done* (its executions, each with what it took and gave), the same on every kind (`KindLists`; built for a database, a connection, a pool). Under the page, what it reads is the new representation alone (not yet: the pages still read the apis of their kinds).

## The kinds there are

| | kinds | provides (types) |
| --- | --- | --- |
| the core, base | `api`, `connection`, `pool`, `database`, `scope` | table definitions (`dmt.schema/1`), canvas (`dmt.canvas/1`), **table scan result** (`dmt.table-scan/1`: a canvas made by a scan), table name list and **option set scan result** (`dmt.table-name-list/1`, `dmt.option-set-scan/1`: the two kinds of `dmt.name-list/1`), scope (`dmt.scope/1`; of tables, of option sets) |
| the core, Migration | `mig-plan`, `mig-exec`, `mig-report`, `diagram` | their documents as today |
| the core, Migration check | `check-plan`, `check-exec`, `check-report` | their documents as today |
| the core, Migration check input | the resources of the input tool | `dmt.check-input/1`, unchanged |
| the core, SQL to FetchXML | `sql-query`, `tsql-text` | their texts |
| plugins | `mig-order-planning` (*Migration order planning*), `er-diagram-visualization` (*ER diagram visualization*), `option-set-listing` (*Option set listing*), `query` (*Query*), `table-compare` (*Table comparison*), `check-documentation` (*Migration check documentation*) | migration order (`dmt.table-order/1`), ER diagram (`dmt.diagram-data/1`), query and its result, comparison and its result |

**No format changes for it; what changes is how scan results are kept** (one item a scan: [What this replaces](#what-this-replaces)). The types are declared over the data as it is written today: a table scan result and the two name lists are types narrowed from what is there (`types/README.md#a-type-narrowed`: the canvas says `origin`, the name list says `kind`).

## What this replaces

| before | after |
| --- | --- |
| two things called a plugin: the plugins of the mechanism, and an action added to a menu of a page | one: a kind in `plugins/{id}/` |
| `backend/dmt/schema/mig_table_order.py`, `backend/dmt/plugins/mig_table_order_excel.py`; orders kept under their database (`{db}.table-order.{id}`), planned from a canvas or from the active reading | the plugin `mig-order-planning`; its orders in its instance, each naming the scan results it was planned from. **The active reading of a database is its scan results joined** (a table as it was read last: `schema_joined`), so planning from every scan result of a database is planning from its active reading |
| a scan result kept as a version of one item (the canvas of a scan, `{db}.table-list`, `{db}.choice-list`), a person choosing among them by moving its head | **each scan result an item of its own, listed one by one** with the scan that made it. What the tool takes a database to be while nothing names a scan result ([the active reading](dmt_core_database.md#the-active-reading)) is each table as it was read last among the scan results the database holds; a scan result no longer wanted is removed |
| `backend/dmt/plugins/er_diagram_html.py` | the plugin `er-diagram-visualization`: the diagram an item it holds, the page a special export of it |
| `backend/dmt/plugins/option_set_excel.py` | the plugin `option-set-listing`: a special export of an option set scan result |
| `backend/dmt/check_input/input_excel.py` | the plugin `check-documentation`: a special export of a resource of the input tool |
| `backend/dmt/plugins/query/`, `table_compare/`; `plugin_*.py`; instances of a tool (`plugin/{host}/{instance}/`) | `plugins/query/`, `plugins/table-compare/` on the framework; instances of the workspace (`plugin/{instance}/`); a result is the item an execution of *Run* gave, and its workbook a special export |
| files kept in `export/{folder}/` with a `.json` beside each | a record of the export, and the file where the person put it |
| a kind said in the kinds of `type.yaml`, `FILE_KIND`, `REFERENCE_BY_KIND`, the graph of each tool | read from its declaration, one at a time as each kind is declared |

## What was there before

**What a workspace held before this is not carried over; what was written as a file is still loaded** (the user, 2026-12-15).

- **A workspace of before is not adopted.** Nothing is moved, converted or kept readable for the sake of data an earlier version of the tool left in a workspace: the structure is made clean, and such a workspace is made anew.
- **A file is the way a thing lasts while the tool changes.** A pack written by any version before is still loaded: each entry is read as its type says it reads the versions before (`types/README.md#versions`), and what it holds becomes items as they are kept now (a database with the scans it carried: each a scan result of its own). So what is worth keeping is written as a file before the tool moves on, and loaded after. A type changed for this keeps saying what it reads of before; an entry no type reads any more is said, with why, never dropped in silence.
- **A part a kind of today keeps is loaded as an item of that kind** (built: `backend/dmt/kind/kind_before.py`, called where a pack is placed): the kind says which parts of which files are its (`beforeList`: the migration orders the file of a database carried, `.table-order.*`), its code brings the data to what the type says now (`Resource.item_of_before`: an order said `from`, a canvas or the active reading, where it says `source` now), and the item says the file (`origin.by: file`, with the part and the resource it was placed as). One that does not read is said in the answer of the import (`beforeList`), never an error of it; nothing of the part is written under the database, and the file written of that database now carries none. **On an import alone**: a file opened as External is placed again each time it is read, so there the part is left out (the file keeps it until it is saved).

## Open points

| | |
| --- | --- |
| *Option set listing*, *Migration check documentation* | names and shape proposed, not confirmed: each holds nothing of its own making and writes a special export of what another holds |
| the block *Migration orders* of the overview of a database | drawn by the board of the database itself from the orders the plugin holds (`graph/database-scenes.js`): the one place where a page of the core names a plugin. A board taking blocks from plugins would end it |
| the pages of a plugin beside its code | they are a folder of the app (`app/frontend/src/plugins/{plugin}/`); `plugins/{plugin}/frontend/` needs the build of the app to take sources from outside its folder |
| what the example data makes of plugins | nothing: what a plugin keeps is the workspace's and no part of an example instance, so the medium example plans no migration order any more (a person plans one in a click) |
| `backend/dmt/kind/` | the name of the module of the framework |
| a result of a plugin as a file | a result is an item, so it could be written as a file and loaded elsewhere; not asked for yet |

## Status

**Python, and Rust behind it** ([dmt_impl_rust.md](dmt_impl_rust.md#what-python-is-ahead-by)): the type system is built in Rust too (`types/rust/`), and **the Rust backend answers the one api itself** (`rust-core/src/kind_*.rs`, `api_kind.rs`; the database as a kind: rust-migration `kind_database.rs`), **running each python plugin through its host** as `HostedResource` does (`kind_host.rs`: the python the serve started, the inputs resolved in Rust and handed over, the lease of its window asked before it carries a write). It draws the plugins of the workspace in the resource graphs, renames their items by their paths, and passes on an import carrying what a plugin keeps (python loads it through `item/of-before`). The parity tests hold the two to each other, and the plugins' tests pass with `DMT_TEST_BACKEND=rust`.

| part | | where |
| --- | --- | --- |
| the type system | built | `types/README.md` |
| a kind declared; the kinds and types of the program | built | `backend/dmt/kind/kind_declare.py`, `core/` |
| items with their origin and what their record says of them (`summary`, `text`, `status`); executions; records of special exports, as files of an instance | built | `kind_store.py` |
| a resource as the framework asks it; the instance of a plugin; an action run, its execution kept | built (a run is the call itself: one beside the call, read while it goes on and cancelled, is not) | `kind_resource.py` |
| references held against what is there; found by type, with the versions of what is kept in versions; an input handed over (a part, an older version of the type, a narrowed type, a version named) | built | `kind_find.py` |
| the one api | built, but `slot/list`, `slot/bind`, `execution/cancel` | `backend/dmt/api/api_kind.py` |
| the file of one item, loaded again (what is loaded says who held it when the file was written) | built | `item/file`, `item/load` |
| an item another resource holds, copied in (localized), or used where it is; the pages listing both for each type a kind takes in | built (python and Rust; the pages of the three plugins; the page of a core kind when one takes anything in) | `item/copy`, `kind_find.py` `copy_type_of`, `KindParts.jsx` `TakenInTable`, `TakeInButtons` |
| a part a file of before carries, loaded as an item of the kind that keeps it now | built (the migration orders of the file of a database) | `kind_before.py`, `dmt/file/file_import.py` |
| the plugins of the workspace in the graph of every tool working on databases; an item renamed by its path | built | `kind_graph.py`, `dmt/core/resource_rename.py` |
| an item as an entry of a pack | not yet | |
| the database as a kind: what was read of it found by type | built over what it keeps today (a scan result is still a version of the canvas of its scan; its scans are not yet actions run through the one api) | `kind/core_database.py`, `core/database.yaml`, `core/type/` |
| what was done on a connection, a pool, a database: the requests of Activity sent to it, each an execution with what it gave; a scan result saying the run that last made it | built (`execution/list`, `execution/get`; one goes with the log of Activity, never alone) | `kind/core_activity.py`, `core_connection.py`, `core/connection.yaml`, `core/pool.yaml` |
| the scan results of a database as items of their own | not yet | |
| `mig-order-planning`, `er-diagram-visualization`, `option-set-listing` | **built, and the only way**: their code in their folders, the app asking them through the one api; the apis of before (`database/order/*`, `er-diagram-html/*`, `option-set-excel/*`, `mig-table-order-excel/*`), their requests of Activity and their modules are gone. Two things of before are not there: a workbook of option sets never scans first, and the example data plans no order | `plugins/` |
| `query`, `table-compare` on the framework, their instances the workspace's; `check-documentation` | not yet | |
| the other kinds of the core declared (scope, the plans, their executions and reports, diagram, the input resources, SQL to FetchXML) | not yet (declared: database, connection, pool) | |
| the pages of the three plugins: its page, an input chosen among what is found by type or loaded from a file, an item and what was done on its page; what a plugin adds to the page of a database | built | `app/frontend/src/kind/`, `src/plugins/{plugin}/`, `src/plugins/index.jsx` |
| the two general lists (what it holds, what was done) on the pages of the core | built on the pages of a database, a connection and a pool (`KindLists` of `app/frontend/src/kind/KindParts.jsx`, above their Activity); the other kinds when they are declared | |
| the host of a plugin as a child process, the protocol | built in python, both ends (the three plugins pass every test of theirs run through it), and the main program's end in Rust (every python plugin runs so behind the Rust backend); inputs are handed inline (a large one as a file: not yet); the child is given the lease of its parent (`DMT_INSTANCE_ID`) but asks none itself: the Rust main program asks it before it carries a write, python's does not yet | `kind_host.py`, `rust-core/src/kind_host.rs` |
| builds carrying `types/` and `plugins/` | built (`resources/backend/type_system`, `resources/plugins`) | [dmt_impl_build.md](dmt_impl_build.md) |

Tests: `types/python/tests/` (the cases), `backend/tests/test_kind.py` (the framework, on two plugins of the tests; again through their hosts; the protocol asked line by line), `test_plugin_hosted.py` (the three plugins through their hosts), `test_plugin_mig_order.py`, `test_plugin_er_diagram.py`, `test_plugin_option_set_listing.py` (each plugin whole: the order itself, the page, the workbook, what a file of before carried; they pass again with `DMT_KIND_HOSTED` naming the plugin, and with `DMT_TEST_BACKEND=rust`); in the app, `app/frontend/tests/kind.test.mjs` (the acts over the one api, the Japanese of every word of the pages).
