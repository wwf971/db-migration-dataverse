<!-- Migration check input: the tool other people write the resources of a migration check with (plans, check actions as resources of their own, scopes, option set mappings), kept apart from the tools that run something. The input mode and the input workspace (a folder of its own), its resources as files of a fixed format, a plan kept in versions (the plan a person makes: its history linear on the general version system, any two versions compared; a single plan beside it), what a resource lacks, everything it holds said as entries (its resources, the base resources, the things of its plugins), packs of any of them, tables found in a database and copied in once, a resource as an Excel workbook, what the Migration check makes of a pack, its graph, its apis. The format itself: chk_impl_input_format.md; its pages: chk_impl_input_ui.md. Parent document: chk_impl.md -->

# Migration check input: Design

**Migration check input** (移行検証入力; `check-input` in ids, paths and apis; **the input mode of the executables holding the migration check**, `DbMigrationTool` and `MigrationCheck`, chosen in the strip at the left of the window: no executable of its own since 2026-12-16) is where the people who know the tables write what a [migration check](chk_impl.md) runs. Whoever develops and runs the check gives them the tool; they write plans, actions, scopes and option set mappings in it, and send them back as a **pack**, one zip file, which the Migration check reads. **Anything the tool holds goes into a pack, alone or together** (a resource written here, a database or a connection tables are found through, a query or a comparison of a plugin), and a pack is read by another input tool, or by the Migration check, **a thing at a time: whoever takes it in chooses what**.

```text
the Migration check (main mode)                    Migration check input (input mode)
  workspace of the data folder                       the input workspace: a folder of its own
        │                                                   │
        │  a database, a connection ── as a file ──────────▶│  imported: tables found by name,
        │  (file/export)                                    │  their columns copied into an action once
        │                                                   │
        │                                                   │  plans · actions · scopes · mappings
        │                                                   │  each one YAML file of the fixed format
        │◀───────────── a pack (one zip) ───────────────────│  (check-input/pack/export): anything of the
        │  check/input/import: a new plan per plan of       │  tool chosen, in a person's order
        ▼  the pack, or its actions into a plan here;       │
  migration check plans, run there                          │◀──── a pack ────▶  another input tool
  (the databases a pack carries taken in too)                  (check-input/pack/import: what is picked)
```

| concept | what it is | where |
| --- | --- | --- |
| **input mode** | a mode of the app: a workspace of its own with the one tool working in it | [The input workspace](#the-input-workspace), [Modes](dmt_impl_ui.md#modes) |
| **the format** | what a resource may say, fixed: `dmt.check-input/1` | [chk_impl_input_format.md](chk_impl_input_format.md) |
| **resource** | a plan, a check action, a scope, an option set mapping: one YAML file each | [The resources](#the-resources) |
| **versioned plan** | **the plan a person makes**: a migration check plan holding its actions and its history, kept by the general version system, linear (only the latest version changed), each version named by an alias if wanted, any two compared. A plan of one version naming actions kept alone is a **single plan** | [A versioned plan](#a-versioned-plan) |
| **entry** | anything the workspace holds that a person makes, names, removes and hands on: a resource of the tool, a base resource, a thing of a plugin | [Entries](#entries) |
| **pack** | entries chosen, written as one zip in the order a person puts them, each under the name it is given there | [Packs](#packs) |
| **the translation** | a pack made resources of the Migration check: the one place the format meets the tool | [Read by the Migration check](#read-by-the-migration-check) |

**Two things this tool is for.** People who did not build the tool get something small: a few kinds, each a list, each resource a page of a few sections. And **the data format stops moving**: what they write is a file of a format declared on its own, which no refactoring of the tools behind it changes.

| part | where |
| --- | --- |
| the format: what each kind may say | `backend/dmt/check_input/input_format.py` |
| the input workspace: where it is, the project it is | `input_home.py` |
| the resources as files: made, read, changed, copied, removed | `input_store.py` |
| a versioned plan: its versions on the general version system, the history linear, two versions compared | `input_version.py` (the comparison: `dmt/plan/plan_compare.py`, `dmt/util/doc_diff.py`) |
| what a resource lacks | `input_problem.py` |
| everything the workspace holds as entries: their tree, a base resource and a thing of a plugin as a file of a pack | `input_entry.py` |
| packs | `input_pack.py` |
| tables found in a database, rules proposed | `input_table.py` |
| a resource as an Excel workbook | `input_excel.py` |
| the graph | `input_graph.py` |
| the plugins it holds | `input_plugin.py` ([Plugins](#plugins)) |
| what an example added to the input workspace writes there: a versioned plan | `example-data/python/dmt_example/check_input.py` ([dmt_impl_example.md](dmt_impl_example.md#in-the-input-workspace)) |
| the apis | `backend/dmt/api/api_check_input.py` |
| a pack read by the Migration check | `backend/dmt/check/check_input_import.py`, apis in `api_check.py` |
| the app | `app/frontend/src/view/CheckInput*.jsx`, `check-input-data.js`, `check-input-act.js` ([chk_impl_input_ui.md](chk_impl_input_ui.md)) |

## The input workspace

**Everything the input tool keeps lies in a folder of its own, apart from every workspace of the tools that run something.** The two exchange files and nothing else.

```text
{data folder}/                 the tools that run something: their workspaces, the configuration of the machine
{data folder}-input/           the input workspace (data → data-input): DMT_INPUT_DATA_DIR names another place
  dmt-project.yaml             a project like any other, saying what it is for (role: check-input)
  input/{kind}/{id}.yaml       the resources of the input tool: plan/ (single plans), action/, scope/, choice-map/
  doc/ … item/real/input-versioned-plan/{itemId}/
                               a versioned plan: an item of the workspace object, a version per version
                               (an example's in item/example/{instance}/, gone with it)
  input/rank.yaml              the order a person gave the resources of each kind (of the workspace, not of a resource)
  doc/, secret/, message/, …   what any workspace keeps for its base resources: the databases and
                               connections imported to find tables by, what was read of them
  plugin/check-input/{plugin}/ what each plugin of the tool keeps, a folder each (Plugins, below)
  export/                      packs and workbooks written for a browser to download
```

- **It is a project** (`input_project()`, made the first time `check-input/workspace` is asked): so the base resources of the app (connections, pools, databases with their readings, the files of them: [dmt_impl_file.md](dmt_impl_file.md)) work in it with no code of their own, and the app shows them with the pages it has.
- **No api of one side reaches the other's folder.** The apis of the input resources refuse a project that is not the input workspace (`input_project_check`); `home/workspace` never answers the input workspace and `project/open` refuses it (`project_role_refuse`). A person cannot open it as the workspace of the tools, nor write an input resource into one.
- **The input resources are files, not items of a workspace object**, but one: every other resource of the app is an item ([dmt_impl_project.md](dmt_impl_project.md#the-workspace-object)); these are kept as the format itself, one file a resource, so that what the tool keeps and what a pack carries are the same text and nothing of the asset layer's shape reaches the format. **A versioned plan is the one kept otherwise**: its history is kept by the general version system of the app, as every resource kept in versions is, an item of the workspace object of the input workspace, and answered and written as a file of the format says it ([A versioned plan](#a-versioned-plan)). A single plan, an action, a scope and a mapping have no versions.
- **One window writes it at a time, apart from the tools** ([Several windows](dmt_impl_config.md#several-windows-on-one-data-folder)): the input workspace has a lease of its own (`lease-input.json`), so a window of the input tool and a window of the tools work at once, neither covered (the user, 2026-12-07); a write of the input store, or of a base resource kept here, asks that lease (`write_guard`). A window of the tools turned to the input mode shows the input workspace, and asks its lease.
- What is configured of the machine (`config.yaml`), what the app remembers (`ui-state.json`) and the leases stay in the data folder: they are of the machine, not of a workspace. An executable holding the input tool alone makes no workspace there.

## The resources

**A resource is one YAML file of the fixed format, and the file is the truth** (`InputStore`): `input/{kind}/{id}.yaml`. A list is the files of a folder read; nothing of a resource is kept beside them.

| kind | what a person writes | names |
| --- | --- | --- |
| `versioned-plan` | **the plan a person makes** (*Migration check plan*): in each version, its name, the names of its two sides, its options, **the actions it holds in the order they run** (each whole, an id of its own in the plan), the scopes of each side | scopes; the mappings its actions go through |
| `plan` | a **single plan** (*Migration check plan (single)*): the names of its two sides, its options, **the actions it names in the order they run**, the scopes of each side; no versions | actions, scopes |
| `action` | **a resource of its own**: what it checks (a row count, a row comparison), its two tables (each a description copied in once), the rows checked on each side, how a row finds its row, the column rules | option set mappings |
| `scope` | a set of tables or of option sets, with groups | — |
| `choice-map` | two option sets and the values of one written as those of the other | — |

- **An action is independent of any plan.** It carries its tables, so it is written, exported and imported alone; a single plan names the actions it runs (`{ id, name }`), and one action stands in several plans. This is what lets an action be written first and put into a plan later, here or in the Migration check. **A versioned plan holds its actions** instead, each its own and kept in its versions: an action written alone is copied into it, and one of it copied out as an action of its own ([A versioned plan](#a-versioned-plan)).
- **An id is given by the tool, never typed; a name is a person's.** A plan, a scope and a mapping are named when made (*Migration check plan 2*); an action may stay without a name and is shown by its two tables (`name_shown`).
- **Depend by name** ([dmt_core_principle.md](dmt_core_principle.md#the-model)): a reference is an id with the name the thing had. Renamed, the name follows where others name it (`name_follow`; renamed by its path like every resource: `resource/rename`). Removed, nothing is refused: what named it says so from then on.
- **A change is a whole write**: `update` replaces keys, puts the result in the form of the format, and refuses it whole when the format does not say it; the file before stays.
- **A file written wrongly by hand is said, not lost**: it is listed with why it is not read (`problem`), and stays until it is put right or removed.
- **The resources of a kind stand in the order a person gives them** ([The order of a list](dmt_core.md#the-order-of-a-list)): dragged in the panel managing the workspace, kept as a rank per resource moved, the unranked after the ranked in the order they were made (`InputStore.move`, `check-input/resource/move`). **A rank is of the workspace, never of the resource**: it lies in one file beside the folders of the kinds (`input/rank.yaml`), so the file of a resource is as it was, the format says nothing of a place in a list, and a pack carries none.

### A versioned plan

**The plan a person makes is a migration check plan kept in versions** (kind `versioned-plan`, its words *Migration check plan*; the plan of the kind `plan`, without versions, is said *Migration check plan (single)*). It holds everything a check runs, version by version: so a version is the plan whole as it was, and two versions are compared action by action.

**Its versions are kept by the general version system of the app** (`input_version.py`): react-doc's asset layer, as every resource of a workspace kept in versions is ([dmt_core_plan.md](dmt_core_plan.md#a-document-in-versions)): an item of the workspace object of the input workspace (kind `input-versioned-plan`, key its id, path `/check-input/versioned-plan/{id}`), a version of the item per version of the plan, each version its note, its alias and its lock as the version system keeps them. The data of a version is the plan as the format says the plan of a version (`{ timeCreated, timeUpdated, plan: { name, description?, note?, source, target, option?, actionList: [action whole], scope? } }`).

**The history is linear, and a version is changed only while it is the latest**: constraints of this tool over a version system that allows more (a version saved into, another made the head, a history that branches), kept by `input_version.py` and nowhere else:

| | what it does | over the version system |
| --- | --- | --- |
| **a change** | any change of the plan (its basics, its options, its scopes, its actions: made, changed, put in order, taken out, renamed) goes **into the latest version** | the head written in place while it is open |
| **Save as a new version** | **the latest kept as it is from then on**, with what is said of it (`note`) and a name for it (`alias`); the next change makes the version after it, from it | the head locked, with its note; a locked head saved makes a new version |
| **an alias** | any version named for people (*first draft*, *as sent*), renamed, or its name taken away; one version a name; named by it wherever a version is named | the version system's alias (react-doc `main/doc_page_impl_asset.md#version-aliases`) |
| what is never done | a version before the latest changed, the head moved back, a version removed | every version but the latest locked; no checkout; a history found with its head elsewhere (moved by another tool) is refused before anything is written, never mended in silence |

- **Any two versions are compared**, as lines of their text (as git shows a change) and **action by action**, either side by side (the version before at the left, the one after at the right) or in one column: the actions matched one to one (the same id, else the same two tables, else alike), each pair with what changed of it key by key, a difference of spacing alone (a space more, an empty line more) said apart and never counted as a change ([Two versions compared](dmt_core_plan.md#two-versions-compared): one comparison for every plan of the app).
- **Its actions are its own**: made in it at once, or **copied in** from actions written alone (each then follows nothing of the action it came from), **copied out** as an action of its own, put in order, taken out; each opened on a page of its own under the plan (`/check-input/versioned-plan/{id}/action/{action}`), renamed by that path. An id of an action is its own within the plan, and stays from version to version: what lets two versions be matched by it.
- **What it lacks is what its latest version lacks** (a version kept is history, and says nothing); what an action it holds lacks is said with the plan (`action-problem`) and on the action's page.
- **What it names is what any of its versions names** (its scopes, the mappings its actions go through): so a pack carrying it carries those too, and a scope it named once is said used by it. A name followed (a scope renamed) goes into its latest version while it is open; a version kept keeps the name it said.
- **A copy is a copy of its history** (*Duplicate*: every version, its aliases and notes, under an id of its own); **removed, it goes with every version** (the item marked deleted, as the asset layer removes).
- **As a file of the format** (its `versionList`, every version whole: [the format](chk_impl_input_format.md#a-versioned-migration-check-plan-versioned-plan)) it goes into a pack, and is taken in by another input tool: new, the same, **or a history that goes on from the one there** (`continues`: the versions it lacks added, whatever is chosen for what differs), or one the one there goes on from (`earlier`: nothing to take), else as any resource that differs.

### Problems

**What a resource still lacks is said, never refused** (`input_problem.py`): a person saves what is half written, and the tool says what it lacks, on its page and where it is chosen for a pack.

| level | when |
| --- | --- |
| `error` | the Migration check could not run it as it is: an action without a table, a key or a condition naming a column its table lacks, a compared rule with no column of the target, a mapping named and not here, an action a versioned plan holds that is not complete |
| `warning` | worth a look, and it goes: no column compared yet, a table with no column, an action or a scope a plan names that is not here (left out), a lookup rule on columns that are no lookups |

Each is `{ level, code, message, side?, column?, kind?, id?, name? }`; the app words it by its code. What the format itself refuses (a way of comparing no list holds) is not a problem: it is refused when written.

## Entries

**Everything the workspace holds that a person makes, names, removes and hands on is said one way: an entry** (`input_entry.py`). The panel a pack is prepared in, a pack itself, and the panel managing the workspace all work on entries, so none of them knows a kind by its name.

| type | kind | its id | as a file |
| --- | --- | --- | --- |
| `input` | `plan` · `action` · `scope` · `choice-map` | its id | its file of the fixed format ([the format](chk_impl_input_format.md)) |
| `resource` | the base resources this tool takes as files (`FILE_KIND`, its `toolList`): `connection` · `pool` · `database` · `scope` (of a database) | its key in the workspace | its resource file, `dmt.resource/1`, the very file its own Export writes ([dmt_impl_file.md](dmt_impl_file.md)): a database with what was read of it, a connection without its secrets |
| `plugin` | `{plugin}.{what}`: the things a plugin declares (`query.query`, `table-compare.comparison`) | its id | the file its plugin keeps of it ([The things of a plugin](dmt_core_plugin.md#the-things-of-a-plugin)) |

An entry is named `{ type, kind, id }`, or by its id as a text, `{type}:{kind}:{id}`; one saying no type is a resource of the tool, as a pack named them before it carried anything else.

**`source_tree` answers them as one tree, in the order of the side panel** (`check-input/entry/tree`): a kind is a folder (the scopes of databases a folder a database, the things of a plugin a folder a plugin), saying what is made in it (`make`); an entry says its name, a few words of what it holds, its page, what it still lacks, **what goes with it into a pack** (`namedList`: the actions and scopes of a plan, the mappings of an action) and **what it names otherwise** (`needList`: a pool its connections and its database, a query its database; a database needs nothing: its file carries what was read of it), and whether a person puts it in order (`isOrdered`).

## Packs

**A pack is the entries a person chose, written as one zip** ([the format](chk_impl_input_format.md#a-pack)): **in the order they put them, each under the name it was given for the pack**.

- **A pack holds exactly what was listed** (`pack_build_entries`). What a resource of the tool names and the pack lacks is said (`missingList`, with whether the workspace has it), and the pack written all the same; the panel preparing a pack adds what a thing names when it is ticked, and says what is still named and not in it. A resource with problems is written as it is, and said. A pack asked for by references alone (`refList`, `pack_select`) still takes what they name with them.
- **A name given for the pack changes nothing here**: the resource is written under it into the pack, the other resources of the pack name it by it (`{ id, name }`), and the workspace keeps its own. A base resource and a thing of a plugin are written under it too.
- **Read, it is shown before anything is written** (`pack_describe`): each entry, in the order of the pack, with its problems and what it is to the workspace (new, the same as here, or here and different; a versioned plan also **here with fewer versions**, `continues`, or **here with later ones**, `earlier`: `state_against`), and **why it cannot be taken** when it cannot (a kind the tool reading it does not take; a scope whose database is not here).
- **Taken in** (`pack_import`), **only what is picked, under the names given** (`pickList`, `nameBy`): an id that is free is added; one here holding the same is left; one here holding something else is, as the person chose, kept beside it under an id of its own (`copy`, the answer chosen to start with: what the pack names of it follows), replaced (`replace`), or left (`skip`). A versioned plan whose history here the pack goes on from takes the versions it lacks (`extended`), whatever is chosen; one here going on from the pack's is left. The resources of the tool first, then the base resources, what is named before what names it (a connection, a database, a pool), then the things of the plugins.
- **A base resource here is never replaced by a pack**: one here and different is taken in beside it under a key of its own, which is said (a note of the import), and what is taken in after it names it by that key (a pool its connections, a query its database). A scope of a database is copied into the database that held it, when that database is here; the database itself brings its scopes with it.

## Tables from a database

**The conveniences of writing an action, and nothing that binds it** (`input_table.py`). The input workspace holds databases imported from files the Migration check wrote (*Export* of a database there: its file carries what was read of it, so no account is needed; or of a connection, to read one with).

| | |
| --- | --- |
| `table_search` | the tables of a database whose names hold the words typed (logical or display name): an autocomplete |
| `side_take` | one table with its columns and the option sets they use, as a side of an action keeps it: **copied once**, saying where it came from (`from`) and following none of it. Read from the database then when it never was |
| `rule_propose` | the columns of the two tables matched and each pair compared the way its types call for: the proposal of the Migration check itself (`rule_list_propose`), put in the form of the format |
| `choice_take`, `table_referred` | the option set of a column, for a mapping; a table a lookup refers to, for the columns of its records |

The database may be removed the moment after: an action is as it was (`test_a_table_is_found_by_words_and_copied_in_once`). A table no database has is written by hand, its columns too.

## A resource as Excel

**Every resource is written as an Excel workbook, in the sheets of the design document of the migration check** (`input_excel.py`; the layout is the one the doc page db-migration-doc draws: its sheet names, row structure and words). Written through the Excel utilities ([dmt_impl_export_file.md](dmt_impl_export_file.md): the font by language, every cell a text).

| resource | sheets |
| --- | --- |
| a plan | 基本情報 (name, sides, options, scopes) · アクション (No, 種類, the two tables, 行の特定方法, 比べる行, a link to its sheet) · a sheet per action · 選択肢の対応 · a sheet per scope it names |
| a versioned plan | its latest version as a plan is written, with **改版履歴** after 基本情報: its versions, the first first (版, 別名, 更新日時, 状態: 確定 / 作成中, the actions it holds, its note) |
| an action | its sheet: ■ アクションの情報 · ■ 比べる行の条件 (the groups drawn as a tree) · ■ 列の対応 (a row per setting of a rule, the rest merged down); 選択肢の対応 when a rule goes through a mapping |
| a scope, a mapping | its sheet |

Beside a sheet stand the tables of the values it may hold (種類, 行の特定方法, 比べる行, 条件, 比べ方, 変換, 対応表にない値). In Japanese or English (`language`). It is written for people to read and review: nothing reads a workbook back.

## Plugins

**The tool holds plugins: small tools of their own beside its kinds** ([dmt_core_plugin.md](dmt_core_plugin.md); declared in `input_plugin.py`). They are for the people writing a check to look at the data they write it about, without leaving the tool:

| plugin | what it is for | |
| --- | --- | --- |
| **Query** | a database of the input workspace asked directly, in SQL or in FetchXML; queries kept, what one answered kept and written as Excel | [dmt_impl_plugin_query.md](dmt_impl_plugin_query.md) |
| **Table comparison** | two tables compared row by row, as a row comparison of a check does: rows in one alone, the same, different; comparisons kept, what one found kept and written as Excel | [dmt_impl_plugin_table_compare.md](dmt_impl_plugin_table_compare.md) |

- **One instance of each**, made for the tool: a person sees the plugin, never an instance (`isSingle`). Each keeps everything it keeps in its own folder of the input workspace, `plugin/check-input/{plugin}/`, apart from the resources of the tool and from the other plugin.
- **What a plugin asks for is a database of the input workspace**, named by id with the name it had: one removed leaves the plugin as it was, saying its database is not here any more.
- **A plugin is no resource of the format, and its things go into a pack all the same**: a query and a comparison are entries ([Entries](#entries)), each written as the file its plugin keeps of it, through the mechanism and with no code of the tool for either ([The things of a plugin](dmt_core_plugin.md#the-things-of-a-plugin)). Another input tool takes them into its own instance of the plugin, the Migration check into its own (it holds the same two plugins).
- They stand in the graph under `/check-input/plugin`, so the side panel lists them under *Plugins* and a click shows the panel of one.

## Read by the Migration check

**One module translates the format into what the Migration check keeps today** (`dmt/check/check_input_import.py`), and it is the only place the two meet. Its apis work on the workspace of the tools:

**A pack is also run as it is, without this translation**: the [Migration check execution tool](chk_impl_exec_tool.md) reads a pack (or a versioned plan file) by itself, on the machine the check is run on, and writes an output folder; nothing of it comes back into a workspace. The two readers are held together by tests ([How the format changes](chk_impl_input_format.md#how-the-format-changes)).

| api | does |
| --- | --- |
| `check/input/inspect { path \| content + name }` | what a pack holds, nothing written: its resources with their problems, its plans, the actions no plan of it names, and what it carries beside them (`carriedList`: each base resource with what it is to this workspace) |
| `check/input/import { …, mode: plan, pickList? }` | **a new migration check plan per plan of the pack**; of a versioned plan, **one in as many versions** |
| `check/input/import { …, mode: into, into, pickList?, paramBySide? }` | **the actions of the pack added to a plan here**, with the mappings they go through (a versioned plan picked: the actions of its latest version) |
| `check/input/import { …, mode: base }` | nothing made of its plans and actions: the base resources it carries alone |
| `… carriedList: [resource:{kind}:{key}]`, in every mode | **the base resources of the pack taken into this workspace first** (a database with what was read of it, a connection, a pool), each a copy as *Import* of its file makes one (`carried_import`, on `resource_entry_import`) |

- **A plan of the pack becomes a plan with two database parameters bound to nothing** (`source`, `target`, labelled by the side names): a person binds them on its page. Bound to nothing is an abnormality, never an error ([Dependencies](chk_impl.md#dependencies)).
- **A versioned plan becomes a migration check plan in as many versions** (`_versioned_plan_make`), both kept by the general version system: each version the translation of one of its own, in their order, with its alias and its note; the latest is the version read. A table keeps its id from version to version, an action the id it has in the input, a mapping its key, a scope is made once: so **its versions differ where the input's did**, and two of them compared there say what two of the input's say. Its earlier versions are not locked there: they are versions of a plan of the Migration check, saved into, checked out and kept by its executions as any.
- **Its tables are the plan's own** ([The tables of a plan](chk_impl.md#the-tables-of-a-plan)): per parameter one table a logical name, the descriptions of every action naming it merged (the first wins a column, later ones add what it lacks; two actions describing one table differently is said), saying they came from a file.
- **A mapping named by a rule becomes a mapping of the plan**; a rule's own stays its own. Its two option sets are put among the plan's, built from what the mapping says of them.
- **One action is translated for no plan too** (`action_translate(action, tableId, noteList)`, `table_definition_of`): what the plugin Table comparison runs a comparison through ([dmt_impl_plugin_table_compare.md](dmt_impl_plugin_table_compare.md)), so an action of the format is made what the Migration check runs in this module and nowhere else.
- **Nothing half written stops the rest**: a rule not complete is kept as not compared with why; a mapping, an action or a scope the pack lacks is left out; each is a line of `noteList`, shown when the import is done.
- **Into a plan here**, a table of the logical name the plan already assumes in the parameter is reused: what differs then shows as the plan's abnormalities, which is the model's way.
- **A database the pack carries is taken in as its file is**: the plan made of the pack is bound to it on its page, by a person. A thing of a plugin the pack carries (a query, a comparison) is taken into the plugin of the Migration check keeping it, which holds Query and Table comparison of its own ([dmt_core_plugin.md](dmt_core_plugin.md#a-host)), what it names of the databases taken in under another key following them.

## As resources

| kind of node (`app/frontend/src/resource.js`) | path |
| --- | --- |
| `check-input` | `/check-input`: the landing page |
| `input-versioned-plan`, `input-plan`, `input-action`, `input-scope`, `input-choice-map` | `/check-input/{kind}`, `/check-input/{kind}/{id}` (`versioned-plan`, `plan`, `action`, `scope`, `choice-map`) |
| `input-plan-action` | `/check-input/versioned-plan/{id}/action/{action}`: an action a versioned plan holds in its latest version, under it |
| the base resources of the input workspace | `/connection`, `/pool`, `/database/…`, as in every tool working on databases; the API systems are left out of this tool's drawing |
| `plugin-list`, `plugin.{plugin}`, `plugin.{plugin}.{what}` | `/check-input/plugin`, `/check-input/plugin/{plugin}`, what a plugin holds under it ([In the graph of its host](dmt_core_plugin.md#in-the-graph-of-its-host)) |

`check-input/graph` (`input_graph`) answers them in the form of `project/graph`. Edges: a single plan to its actions (`runs`) and its scopes (`narrowed by`), a versioned plan to the scopes its latest version names, an action (one a versioned plan holds too) to the mappings its rules go through (`through`); a reference that finds nothing has no edge. A node says its worst problem as its status; a versioned plan of an example, `isExample`.

## The apis

| | |
| --- | --- |
| the workspace, the format | `check-input/workspace` (not of a project: answers the input workspace, made the first time), `check-input/format` (its kinds and the values of its lists) |
| resources | `check-input/resource/list { kind? }`, `/get { kind, id }` (with `problemList`, `usedByList`, `namedList`; a versioned plan: its latest version as its page reads it, its actions in short, its versions without their plans), `/create { kind, name?, data? }`, `/update { kind, id, patch }` (a versioned plan: keys of the plan of its latest version), `/duplicate`, `/remove`, `/move { kind, id, before? \| after? }` |
| a versioned plan's history | `check-input/versioned-plan/version/list { id }` (each numbered, its alias, note, lock, how many actions), `/get { id, version }` (one as it was: its plan and its text), `/save { id, note?, alias? }` (Save as a new version: the latest kept as it is), `/alias/set { id, version, alias }`, `/compare { id, before?, after?, context? }`; a version named by its number (`3`, `v3`), its alias or its id |
| the actions a versioned plan holds | `check-input/versioned-plan/action/get \| create \| update \| remove { id, action, … }`, `/order { id, idList }`, `/take { id, actionList }` (actions written alone copied in), `/copy-out { id, action, name? }` (one made an action of its own) |
| entries | `check-input/entry/tree` (everything the workspace holds, as one tree) |
| packs | `check-input/pack/export { entryList: [{ type?, kind, id, name? }], name?, description?, path? \| fileName? }` (exactly these, in this order, under these names; or `refList`, `isNamedTaken?`: resources of the tool with what they name; with `isYaml`, `path` and `fileName` of each entry: no pack, each thing a YAML file of its own in that folder, [dmt_impl_pack.md](dmt_impl_pack.md#yaml-files-instead-of-a-pack)), `/select { refList, isNamedTaken? }`, `/download { exportId }`, `/inspect { path \| content + name }`, `/import { …, onConflict: copy \| replace \| skip, pickList?, nameBy? }` |
| tables | `check-input/table/search { database, text }`, `/table/take { database, table, isLive? }`, `/table/referred`, `check-input/rule/propose { source, target }`, `check-input/choice/take { database, table, column }` |
| Excel | `check-input/excel/export { kind, id, language, path? \| fileName? }`, `/excel/download { exportId }` |
| the graph | `check-input/graph` |
| in the Migration check | `check/input/inspect`, `check/input/import` (above) |

Every answer is `{ code, message, data }` ([Answers](dmt_impl_api.md#answers)); from the command line every one is reached with `dmt call`.

**The Rust version** (`rust-check-input/`, [dmt_impl_rust.md](dmt_impl_rust.md#status)) answers these under the same names, the same answers and the same files, its plugins and the packs carrying their things too; it passes the workbooks to python.

## Tests

`backend/tests/test_check_input_version.py`: two versions compared as lines and as matched items, spacing told apart (`TestDiff`); a history in its form, a change into the latest, a version kept as it was, aliases, a head moved elsewhere refused, what it lacks and names, a copy of a history (`TestHistory`); two versions compared action by action (`TestCompare`); a pack carrying a history taken whole, then its later versions, one that differs kept beside or replacing, its workbook (`TestPackOfHistory`); its apis (`TestApi`); the Migration check making a plan of it in as many versions, named and compared there (`TestReadByTheCheck`); the example (`TestExample`). `backend/tests/test_check_input.py`: the format (`TestFormat`); the input workspace a folder of its own that no other tool opens, and a workspace of the tools holding no input resource (`TestWorkspace`); a resource a file of the format, changed, copied, removed, what names it and a name that follows, a file written wrongly said (`TestStore`); what an action and a plan lack (`TestProblem`); what a resource names going with it, a pack read again as it was written, what a pack may not be, taken in by what each resource is to the workspace (`TestPack`); a resource put in order beside its file (`TestOrder`); the tree of what there is, a pack of anything in a person's order under the names given, only what is picked taken into another workspace (a base resource never replaced, what names it following its key), a thing of a plugin through the mechanism, the Migration check taking the base resources of a pack (`TestEntry`); a table found by words and copied in once, the database removed and the action as it was (`TestTable`); the graph and the apis (`TestApi`). `test_check_input_excel.py`: the workbooks read back. `test_check_input_import.py`: a pack made a plan that runs once its databases are bound, tables merged, what is left out said, actions added to a plan here, and the lists of the format held against the tool's. `app/frontend/tests/check-input.test.mjs`: the modes, the adapters of a rule, the words.
