<!-- Scopes: a set of tables, or a set of option sets, kept under the resource that holds it (a database, a migration plan, a migration check plan); its items and how they are held against what was read; its groups and how a scope is named with them; what a tool takes to be of concern through scopes; importing and deriving one; the apis; the pages of the app. Parent document: dmt_core.md -->

# Scope

A real database holds hundreds to thousands of tables and option sets, and a piece of work is about a few dozen of them. **A scope says which ones are of concern**: it is a set of tables, or a set of option sets, kept as a resource of its own. Everything that would otherwise work on the whole database (a migration plan, a migration check plan, the migration order of the tables, a view of its tables) works on what a scope keeps of it.

```text
database ──── scans ───▶ what was read: 1 200 tables, 3 000 option sets
    │
    └── scope "Facility" (tables)        items: new_building, new_floor, 設備, … (by logical name, display name, or both)
          ├ group Masters                 a subset of the items with a name
          └ group Ledgers                 an item may be in several groups, or in none

a plan ────── parameter source: tables of concern = Facility:{Masters,Ledgers}
(mig-plan,                       │  held against what was read of the database, each time the plan is resolved
 check-plan)                     ▼
                         11 of 1 200 tables: what its forms offer, what it maps or checks, its suggestions pair
```

| concept | what it is |
| --- | --- |
| **scope** | a set of tables (`type: table`) or a set of option sets (`type: choice`), with a name |
| **holder** | the resource a scope is kept under: a database, or a plan (a migration plan, a migration check plan). A scope lies in the data folder of its holder and goes when its holder goes |
| **item** | one thing the scope names: by its logical name, its display name, or both |
| **group** | a subset of the items of one scope, with a name: a way of sorting what is of concern |
| **of concern** | what a scope keeps of a reading: computed each time, never kept |

**A scope says what is of concern, never what there is.** It holds names; whoever uses it holds those names against a reading (the names listed of a database, its active reading, a scan result), and takes what they find there.

## Where it is kept

A scope is an item of the workspace object ([dmt_core.md](dmt_core.md#where-it-is-kept)), under the key of its holder:

```yaml
# {holder}.scope.{id}: kind scope      path {path of the holder}/scope/{id}
type: table                    # or choice
name: Facility
description: ''
itemList:
  - { logical: new_building, name: 建物, groupList: [g1], rank: i }   # by logical name, the display name beside it
  - { name: 設備, rank: r }                                            # by display name alone
  - { logical: new_floor, groupList: [g1, g2], rank: v }
groupList:
  - { id: g1, name: Masters, description: '' }
  - { id: g2, name: Ledgers }
from: { holder: …, scope: … }            # imported: where it was copied from
derive: { scope: …, kind: both, database: …, groupList: [] }   # option sets derived from a table scope
rank: i                                  # its place among the scopes of its holder of its type: absent until moved
```

| holder | key | path |
| --- | --- | --- |
| a database | `{db}.scope.{id}` | `/database/{db}/scope/{id}` |
| a migration plan | `{plan}.scope.{id}` | `/mig-plan/{plan}/scope/{id}` |
| a migration check plan | `{plan}.scope.{id}` | `/check/plan/{plan}/scope/{id}` |

A kind of resource that may hold scopes is one call of `holder_register` (`backend/dmt/scope/scope_store.py`): where its scopes stand in the path system, and which databases they are held against (a database: itself; a plan of either kind: the databases its database parameters are bound to).

## Order

**The items of a scope stand in an order a person gives them, one for the whole scope**: a group has no order of its own, it shows its items in the scope's. Each item has a rank (`rank`, a text of `dmt/util/rank.py`, as the connections are ordered): moving an item gives it a rank between its two new neighbours and changes nothing else, so a scope of thousands of items is reordered one item at a time.

- **A scope kept before items had ranks is in the order its items were added.** It is given ranks in that order when it is read (`item_list_ranked`, `scope_match.py`), and keeps them when it is next written: nothing has to be migrated.
- An item added goes last; one added again keeps its place; a copy (duplicated, imported) keeps the order; items replaced whole (`scope/update`) or derived again take the order they are given.
- `scope/item/move { holder, id, item, before? | after? }`: right before one item, right after one, or last with neither. Moved among the items a group, a search or a state shows, an item goes beside the one it now stands next to there.
- What is of concern of a reading is not in this order: a tool reading a scope takes the tables of the reading it finds ([Of concern](#of-concern)).

**The scopes of a holder stand by type, then in the order a person gives them**: those of tables first, those of option sets after them, and within a type by the rank of each scope (`rank`, written in place by `scope/move { holder, id, before? | after? }`, never a version of the scope; absent until it is first moved, a scope without one after those that have one, in the order they were made: [The order of a list](dmt_core.md#the-order-of-a-list)). A scope is put among those of its own type only: beside one of the other type it is refused, and the app says why. A copy (duplicated, imported) is the last of its type.

## Matching

**An item is held against the names of a reading, and finds what it names there, or does not** (`scope_match`, `backend/dmt/scope/scope_match.py`). Names are compared without case, width or spaces.

| an item says | it finds | state |
| --- | --- | --- |
| a logical name | the table (or option set) of that logical name | `matched` |
| a logical name and a display name | by the logical name; when that is gone, by the display name | `matched` |
| a display name | every one of that display name | `matched`; several: `ambiguous`, all of them taken, and said |
| a name nothing has | nothing | `missing` |

- **A missing item is a warning, and the rest goes on.** A scope whose items find nothing at all (or an empty scope) narrows nothing worth working on: whoever uses it says so. A plan, whose users name their tables themselves (the table maps of a migration plan, the actions of a migration check plan), then takes every table as of concern and says the scope is lost (`scope-missing`, [Dependencies](dmt_core_plan.md#dependencies)); a scope is a dependency named like any other, never one whose absence breaks what names it.
- A name that finds nothing is kept: it may be found once the database is read again.
- A scope of a database is held against every table whose name was listed (`scan-table-list`) and every table read with its columns, and against every option set read. A table only listed is found, and said not to have its columns read.

## Groups

**A group is one more subset of the items of its scope.** An item may be in several groups, or in none. What an item is in is kept on the item (`groupList`: the ids of its groups), so:

- an item taken out of the scope leaves every group with it;
- an item taken out of a group stays in the scope, and in its other groups;
- an item put into a group that the scope lacks is added to the scope;
- a group removed takes nothing out of the scope.

**Whatever names a scope may name groups of it**: the whole scope, one group, or several together (the items in any of them). As a text, with the names a person gave:

```text
Facility                      the whole scope
Facility:all                  the same, said outright
Facility:Masters              one group
Facility:{Masters,Ledgers}    several groups: the items in any of them
```

It is kept as `{ holder, scope, groupList? }` with the **ids** of the groups (a name may change, an id does not); no group named is the whole scope. So the name of a group is its own in its scope (whatever the case), is never `all`, and holds none of `: { } ,`. `scope/ref/resolve` reads such a text (names or ids) and answers the reference with what it selects. A group something names is not removed.

## Of concern

**What a tool takes as the tables and the option sets of concern of a database is its reading narrowed by scopes** (`reading_scoped`, `backend/dmt/scope/scope_set.py`):

| | given a scope | given none |
| --- | --- | --- |
| tables of concern | the tables of the reading the items of the scope (or of its groups named) find | every table read |
| option sets of concern | those its items find; or, **derived**, those the columns of the tables of concern use (`{ from: tables, kind: both / local / global }`) | every option set read |

It is computed each time it is asked, so a scope changed, or a database read again, is followed at once. It answers a reading of the same shape holding what is of concern alone, with what the scopes did (`concern`: how many of how many, the scope as it is named, what was not found) and the problems met.

Its users:

- **a plan** (a migration plan, a migration check plan): each database parameter names the scopes of its tables and of its option sets, held against the definitions of the parameter whoever holds them (its database, the plan, another database: a scope is a set of names; the definitions are the plan's own tables there over its database as read: [Parameters](dmt_core_plan.md#parameters)); what is of concern narrows what its forms offer and propose (and what a migration plan made without a list of tables maps), and its users (table maps, actions) name their tables (tables of the plan's own) themselves ([dmt_core_mig_plan.md](dmt_core_mig_plan.md#its-two-databases), [chk_impl.md](chk_impl.md#of-concern)). A parameter localized copies the scopes of its database it is narrowed by into the plan;
- **the migration order of tables** of a database, computed for every table read or for those of a table scope ([dmt_core_database.md](dmt_core_database.md#the-migration-order-of-tables));
- **every view of tables** narrowed by a table scope ([Narrowing a view](#narrowing-a-view)): a scan result or a canvas read narrowed (`canvas/get`), the other views filtering by `scope/select`;
- **the suggestions**, given a set of tables ([dmt_impl_suggest.md](dmt_impl_suggest.md)).

## Narrowing a view

**Every visualization of tables can be narrowed to a table scope, and every visualization of option sets alone to an option set scope.** A real database holds thousands of tables; a diagram of all of them is unreadable and slow, and a person works on a part of it at a time. So wherever the app draws tables (an ER diagram, a lookup matrix, the relationships, the index of a scan, the scene of one table, a migration plan, a migration execution, a migration check plan, a migration order, what is exported of them), a chip in the bar of that view chooses the scope it is narrowed by. **A new view that draws tables gets the chip too**: it is not a feature of some views, it is what a view of tables is ([dmt_core_principle.md](dmt_core_principle.md#the-model)).

- **What the scope keeps is drawn; the rest is not** (it narrows, it does not mark). A lookup or a dependency leaving what is kept stays visible the way the view shows something it does not draw: the table it reaches as a small outside card, a line ending outside. Nothing is dropped silently.
- **A view of tables takes a table scope alone**; the option sets drawn beside the tables follow them (those their columns use). Only a view of option sets alone (a scan of option sets, the option sets exported) takes an option set scope. (The user's decision of 2026-11-29, for the time being.)
- **A view of two databases** (a migration plan, a migration execution, a migration check plan with its database parameters) has **a chip per side**, each offering the scopes of that side's database (and, for a migration check plan, the plan's own).
- A scope, or **some of its groups** together (*Lease business:{Places,Leases}*): ticking groups in the panel of the chip.
- The chip is filled while a scope narrows the view, and says how many are drawn of how many (*Lease business:Places · 6/36*); its panel says how many items of the scope find nothing. A scope that keeps nothing of the view says so in the view's place, never an empty canvas.
- **The scope chosen is remembered per view** (the remembered state of the app, never the browser's): a scan result or a canvas of a database under `database.readingChosen` (`{database}/{canvas}/scope`, shared by the overview of the database and the page of the canvas), any other view under `scope.viewChosen` (`{view}` to `{holder}/{scope}/{group},{group}`; the views: `mig-plan:{id}:source|target`, `mig-exec:{id}:source|target`, `check-plan:{id}:{param}`, `check-exec:{id}:{param}`, `order:{database}/{id}`).
- Narrowing a view changes nothing kept: the canvas, the plan stay whole. A canvas made by hand is edited whole (its chip is greyed out while it is edited, and says why).

| view | narrowed by | how |
| --- | --- | --- |
| a scan result of a database, in its overview and on its page (every view of it: ER diagram, lookup matrix, relationships, index, a table's scene) | a table scope (a scan of option sets: an option set scope) of the database | `canvas/get { tableScope | choiceScope }` reads it narrowed (`DatabaseObject.canvas_view`) |
| a canvas made by hand, looked at | a table scope of the database | the same |
| the ER diagram drawn (the plugin *ER diagram visualization*) | a table scope of the database holding the scan result, the one the scan result is looked at through to start with | the input `scope` of its action `draw` (found by type, with `groupList`): the diagram says the scope in its title and its source |
| the option sets written as Excel (the plugin *Option set listing*) | an option set scope | the input `scope` of its special export `workbook`, matched against the scan result written |
| a migration plan, a migration execution | a table scope per side (chips *Source*, *Target*) | the app filters what it draws by what `scope/select` answers (`migPlanBoardScoped`, `migMapScoped`, `migPlanScoped`): a map drawn when both its tables are, a map leading out said on its table's card, a group waited for out of the scope an outside card; the execution's block map and scenes alike ([dmt_core_mig_plan.md](dmt_core_mig_plan.md#in-the-app), [dmt_core_mig_exec.md](dmt_core_mig_exec.md#in-the-app)) |
| a migration check plan, a migration check execution and its report | a table scope per database parameter the actions name (of its database, or of the plan's own) | an action drawn when each side with a scope has its table in it, keeping its number; the mappings it goes through; the execution's batches and actions, the report's by action, the figures still of the whole, said so ([chk_impl_ui.md](chk_impl_ui.md)) |
| a migration order, on its page and in the overview of its database | a table scope of its database | the scope's tables at their levels (empty levels left out, so the gaps show), how many outside tables each looks up or is looked up by, a cycle crossing the scope drawn whole with its outside members as outside cards (`tableOrderNarrow`); the lists of its page follow the same chip ([dmt_core_database.md](dmt_core_database.md#the-migration-order-of-tables)) |

`scope/select { ref: { holder, scope, groupList? }, database? }` answers what a scope named by its reference selects of the database it is held against: the logical names it finds, how many of its items find nothing, its text. A view built in the app filters by it; nothing of the answer is kept.

## Imported, derived

- **Imported** (`scope/import`): a scope of another holder copied into this one, with its groups: a database's into a plan given that database (a migration plan, a migration check plan), a plan's into its database. A copy that remembers where it came from (`from`) and follows nothing afterwards.
- **Derived** (`scope/derive`): an option set scope made from a table scope of the same holder (the whole of it, or groups of it): the option sets the columns of its tables use, the local ones, the global ones, or both, as the database was read ([dmt_impl_suggest.md](dmt_impl_suggest.md#option-sets-of-tables)). It remembers what it was derived from (`derive`), so it is derived again when the tables change.
- Two sides that are the same database, or that call their tables the same, **share a scope**: each side keeps what it finds of it. A scope of a plan is one both of its sides may name.

Example data stays isolated ([dmt_core.md](dmt_core.md#example-data-is-isolated)): a scope lies in the data folder of its holder, and one imported across the boundary of an example is refused.

## A scope as a file

**A scope is handed on as a pack**, as every major resource is ([dmt_impl_pack.md](dmt_impl_pack.md); its entry, [dmt_impl_file.md](dmt_impl_file.md)): written alone or with others, kept, sent, and **imported into any database or plan**, whatever held it where it was written. It is a part of its holder (`{holder}.scope.{id}`), so it is a *held* kind of file (`heldUnder` of `FILE_KIND`): never opened as External, never imported under the key it had.

| | how | what it does |
| --- | --- | --- |
| **written** | `pack/export { entryList: [{ kind: scope, id: {holder}.scope.{id} }] }` (*Export…* of the page of a scope: the scope, never its holder) | a pack whose entry holds the scope: its name, description, items in their order, groups; it says what held it (`heldBy: { kind, key, name }`), said and never followed |
| **read** | `pack/inspect { …, holder? }` | each scope of the pack with what held it, what it is a set of and how many items and groups (`scope`), and whether it can be taken (into the holder named, else into what held it, which must be here; one whose holder is in the pack too comes in that holder's own file, never a second time) |
| **imported** | `scope/import { holder, source: { path } \| { content, name }, entry? }` (*Import a scope…* of the page of a database or a plan: the scope of the pack, or of several the one chosen), or `pack/import { …, holder? }` (`scope_import_pack`, the held import of the kind) | **a copy in the holder chosen**: its items and groups as they were, its own name or the one given, and **where it came from** (`from: { file, holderName, holderKind }`: the file, and what held it there, by name alone: a key of the workspace it was written in names nothing here, and the rule of the data folders would read it as a relation). What it was derived from is not carried: it is a scope of its own here |

Taken in by `pack/import` without a holder named, a scope goes into what held it when that is here, and is said not taken otherwise; a holder is a database, a migration check plan or a migration plan (`scope/holder/list { tool? }` lists them, those of the tool shown). A pack holding no scope is refused by *Import a scope…*, saying so. A scope file a version before packs wrote is read as a pack of one.

## The apis

| | |
| --- | --- |
| scopes | `scope/list { holder, database? }` (each with what it matches, in their order), `/get { holder, id, database? }` (every item with what it finds, what uses it), `/create { holder, type, name?, itemList? }`, `/update`, `/move { holder, id, before?, after? }` ([Order](#order)), `/duplicate`, `/remove` |
| items | `scope/candidate/list { holder, type }` (the names a scope may take), `scope/item/add { holder, id, itemList, groupList? }`, `/item/remove`, `/item/move { item, before?, after? }` ([Order](#order)), `scope/missing/remove` (the items that find nothing, taken out) |
| groups | `scope/group/create { holder, id, name?, itemList? }`, `/group/update { group, name?, description? }`, `/group/item/set { group, itemList, isIn }`, `/group/remove`, `scope/ref/resolve { holder, text }` |
| a view narrowed | `scope/select { ref, database? }`: what a scope named by its reference selects ([Narrowing a view](#narrowing-a-view)) |
| from another | `scope/import { holder, source: { holder, scope } \| { path } \| { content, name } }` (of another holder, or of a scope file: [A scope as a file](#a-scope-as-a-file)), `scope/import/candidate/list`, `scope/holder/list { tool? }`, `scope/derive { holder, id, kind, groupList?, into? }` |
| as a file | `pack/export`, `pack/inspect`, `pack/import { …, holder }` ([dmt_impl_pack.md](dmt_impl_pack.md)) |

`holder` is the id of the database or of the plan; `database` chooses which database of the holder the scope is held against (a parameter id of a plan), its first by default. A scope is renamed by its path, as every resource is.

## In the app

The scopes are a module of their own, `app/frontend/src/scope/`, which knows its holder only by its id; a page holding scopes mounts it.

```text
scope/ScopeSection.jsx    the scopes of a holder as a section of its page: a table, the buttons making one
scope/ScopeDetail.jsx     the page of a scope
scope/ScopeDialog.jsx     its forms: items added from what was read or by names, a group, import, derive, remove
scope/ScopeRefField.jsx   a field choosing a scope and the groups of it: wherever something names a scope
scope/ScopeViewChip.jsx   the chip of a view narrowed by a scope (its panel: no scope, a scope, some of its
                          groups), and useScopeSelect (what a scope selects, for a view filtering by it)
scope/scope-view.js       the scope of a view remembered, the words of the chip (pure; tested)
scope/scope-data.js       what they compute (pure; tested), scope-act.js what makes a scope at once
```

| where | what |
| --- | --- |
| the page of a database, of a migration plan, of a migration check plan | **Scopes**: a tight table (what each is a set of, its items, its groups, how many it finds, what is not found), the scopes of tables then those of option sets, **each moved among those of its type by a handle dragged or by up and down at the end of its row** (`ReorderTable`; dropped among the other type it moves nothing, and a notice says why); *New table scope*, *New option set scope* (made at once, with a name of its own, and opened), *Import a scope…* (a questionnaire, `StepDialog`: from where, *A scope of a resource here* or *A scope file*; then the scope, or the file chosen with what it holds; then its name); a row opens the scope, and its buttons derive option sets from it, duplicate it, remove it. The overview of a database lists them as a block too, each group one step in under its scope |
| every view of tables (and of option sets alone) | **the scope chip** (`ScopeViewChip`) in the bar of the view: no scope, a scope of the type the view draws, or some of its groups; what it keeps beside its name (*Members:Core · 2/7*), filled while it narrows ([Narrowing a view](#narrowing-a-view)). Its panel stays where it opened (at the left edge of the chip as it was then) while groups are ticked: the words of the chip change its width, and a panel anchored to it would move sideways at every tick |
| the page of a scope | what it is (kept under, items, groups, derived or imported from: another resource as a link, a file as its name and what held it there), *Export…* in its ⋯ (a file of its own), what it is held against (a plan with several databases chooses which) and what uses it; **its items in the scope's order** (their place, `#`), each with its state and what it finds, under a search and a switch of states, **moved by a handle dragged or by up and down at the end of its row** (`ReorderTable`; shown moved at once, then read again); **the row of its groups** |
| the row of the groups | *All*, each group with how many items it holds, *In no group*: one chosen narrows the items to its own, and shows its buttons (rename or describe, remove). **+** makes a group at once |
| an item | the groups it is in, with a menu ticking them; a cross taking it out of the scope |
| the items shown | put into a group together, or taken out of the group chosen (what the search, the states and the group leave) |
| a field naming a scope (`ScopeRefField`) | the scope, and beside it the groups of it (none ticked: all of it); the reference reads under the field as it is written: *Named Facility:{Masters,Ledgers}* |

Items are added from what was read (a list of names ticked under a search, narrowed to custom, system, N:N tables or to those whose columns were read; kept by logical name with the display name beside it, or by one of the two alone) or by names typed or pasted, one per line. Both forms offer to put what they add into a group.

## Tests

A scope in a pack: `backend/tests/test_file.py` (`test_a_scope_pack_is_imported_into_a_holder_chosen`: written alone and imported into a holder of another workspace; inspected; said not taken without a holder here, never opened as External, refused into what holds no scope; imported into a plan with its items, groups and where it came from, a key of where it was written never kept; its bytes imported into another database) and `test_pack.py` (a scope file of a version before packs) and `app/frontend/tests/scope.test.mjs` (the page of a scope exports the scope; where a file it came from is said; its words in Japanese). `backend/tests/test_scope.py`: an item found by logical name, display name or both, a display name several share, a missing item; a scope made, changed, held against what was read, renamed, in the graph; duplicated, imported, derived and derived again; groups (membership, an item leaving its groups, a scope named as a text, a group named not removed); the order (a scope kept without ranks ranked as it was added, an item moved before, after, last, a group in the scope's order, an item added last; the scopes of a holder put in order within their type, a copy the last of its type); what is of concern of a migration check plan; a scope named by its reference selecting its tables and its groups, the ER diagram and the option sets exported narrowed (`ViewNarrowedCase`). `app/frontend/tests/scope-view.test.mjs`: the scope of a view remembered, the words of the chip and their Japanese. `app/frontend/tests/scope.test.mjs`: names typed read as items, a reference as a text and as the value of a field, the name of a group, what is of concern in words.
