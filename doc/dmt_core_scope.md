<!-- Scopes: a set of tables, or a set of option sets, kept under the resource that holds it (a database, a check plan); its items and how they are held against what was read; its groups and how a scope is named with them; what a tool takes to be of concern through scopes; importing and deriving one; the apis; the pages of the app. Parent document: dmt_core.md -->

# Scope

A real database holds hundreds to thousands of tables and option sets, and a piece of work is about a few dozen of them. **A scope says which ones are of concern**: it is a set of tables, or a set of option sets, kept as a resource of its own. Everything that would otherwise work on the whole database (a check plan, the migration order of the tables, later a canvas or a migration schema) works on what a scope keeps of it.

```text
database ──── scans ───▶ what was read: 1 200 tables, 3 000 option sets
    │
    └── scope "Facility" (tables)        items: new_building, new_floor, 設備, … (by logical name, display name, or both)
          ├ group Masters                 a subset of the items with a name
          └ group Ledgers                 an item may be in several groups, or in none

check plan ── parameter source: tables of concern = Facility:{Masters,Ledgers}
                                 │  held against what was read of the database, each time the plan is resolved
                                 ▼
                         11 of 1 200 tables: what its forms offer, its actions name, its suggestions pair
```

| concept | what it is |
| --- | --- |
| **scope** | a set of tables (`type: table`) or a set of option sets (`type: choice`), with a name |
| **holder** | the resource a scope is kept under: a database, or a check plan. A scope lies in the data folder of its holder and goes when its holder goes |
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
```

| holder | key | path |
| --- | --- | --- |
| a database | `{db}.scope.{id}` | `/database/{db}/scope/{id}` |
| a check plan | `{plan}.scope.{id}` | `/check/plan/{plan}/scope/{id}` |

A kind of resource that may hold scopes is one call of `holder_register` (`backend/dmt/scope/scope_store.py`): where its scopes stand in the path system, and which databases they are held against (a database: itself; a check plan: the databases of its parameters).

## Order

**The items of a scope stand in an order a person gives them, one for the whole scope**: a group has no order of its own, it shows its items in the scope's. Each item has a rank (`rank`, a text of `dmt/util/rank.py`, as the connections are ordered): moving an item gives it a rank between its two new neighbours and changes nothing else, so a scope of thousands of items is reordered one item at a time.

- **A scope kept before items had ranks is in the order its items were added.** It is given ranks in that order when it is read (`item_list_ranked`, `scope_match.py`), and keeps them when it is next written: nothing has to be migrated.
- An item added goes last; one added again keeps its place; a copy (duplicated, imported) keeps the order; items replaced whole (`scope/update`) or derived again take the order they are given.
- `scope/item/move { holder, id, item, before? | after? }`: right before one item, right after one, or last with neither. Moved among the items a group, a search or a state shows, an item goes beside the one it now stands next to there.
- What is of concern of a reading is not in this order: a tool reading a scope takes the tables of the reading it finds ([Of concern](#of-concern)).

## Matching

**An item is held against the names of a reading, and finds what it names there, or does not** (`scope_match`, `backend/dmt/scope/scope_match.py`). Names are compared without case, width or spaces.

| an item says | it finds | state |
| --- | --- | --- |
| a logical name | the table (or option set) of that logical name | `matched` |
| a logical name and a display name | by the logical name; when that is gone, by the display name | `matched` |
| a display name | every one of that display name | `matched`; several: `ambiguous`, all of them taken, and said |
| a name nothing has | nothing | `missing` |

- **A missing item is a warning, and the rest goes on.** A scope whose items find nothing at all (or an empty scope) cannot be worked on: that is an error of whoever uses it.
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

- **a check plan**: each database parameter names the scopes of its tables and of its option sets; everything of the plan works on what is of concern ([chk_impl.md](chk_impl.md#of-concern));
- **the migration order of tables** of a database, computed for every table read or for those of a table scope ([dmt_core_database.md](dmt_core_database.md#the-migration-order-of-tables));
- **a scan result looked at**: a canvas read narrowed to a table scope (or an option set scope, for the scan of option sets) of its database, as the overview of a database shows it ([dmt_core_database.md](dmt_core_database.md#canvases));
- **the suggestions**, given a set of tables ([dmt_impl_suggest.md](dmt_impl_suggest.md)).

## Imported, derived

- **Imported** (`scope/import`): a scope of another holder copied into this one, with its groups: a database's into a check plan given that database, a plan's into its database. A copy that remembers where it came from (`from`) and follows nothing afterwards.
- **Derived** (`scope/derive`): an option set scope made from a table scope of the same holder (the whole of it, or groups of it): the option sets the columns of its tables use, the local ones, the global ones, or both, as the database was read ([dmt_impl_suggest.md](dmt_impl_suggest.md#option-sets-of-tables)). It remembers what it was derived from (`derive`), so it is derived again when the tables change.
- Two sides that are the same database, or that call their tables the same, **share a scope**: each side keeps what it finds of it. A scope of a plan is one both of its sides may name.

Example data stays isolated ([dmt_core.md](dmt_core.md#example-data-is-isolated)): a scope lies in the data folder of its holder, and one imported across the boundary of an example is refused.

## The apis

| | |
| --- | --- |
| scopes | `scope/list { holder, database? }` (each with what it matches), `/get { holder, id, database? }` (every item with what it finds, what uses it), `/create { holder, type, name?, itemList? }`, `/update`, `/duplicate`, `/remove` |
| items | `scope/candidate/list { holder, type }` (the names a scope may take), `scope/item/add { holder, id, itemList, groupList? }`, `/item/remove`, `/item/move { item, before?, after? }` ([Order](#order)), `scope/missing/remove` (the items that find nothing, taken out) |
| groups | `scope/group/create { holder, id, name?, itemList? }`, `/group/update { group, name?, description? }`, `/group/item/set { group, itemList, isIn }`, `/group/remove`, `scope/ref/resolve { holder, text }` |
| from another | `scope/import { holder, source: { holder, scope } }`, `scope/import/candidate/list`, `scope/derive { holder, id, kind, groupList?, into? }` |

`holder` is the id of the database or of the check plan; `database` chooses which database of the holder the scope is held against (a parameter id of a plan), its first by default. A scope is renamed by its path, as every resource is.

## In the app

The scopes are a module of their own, `app/frontend/src/scope/`, which knows its holder only by its id; a page holding scopes mounts it.

```text
scope/ScopeSection.jsx    the scopes of a holder as a section of its page: a table, the buttons making one
scope/ScopeDetail.jsx     the page of a scope
scope/ScopeDialog.jsx     its forms: items added from what was read or by names, a group, import, derive, remove
scope/ScopeRefField.jsx   a field choosing a scope and the groups of it: wherever something names a scope
scope/scope-data.js       what they compute (pure; tested), scope-act.js what makes a scope at once
```

| where | what |
| --- | --- |
| the page of a database, the page of a check plan | **Scopes**: a tight table (what each is a set of, its items, its groups, how many it finds, what is not found); *New table scope*, *New option set scope* (made at once, with a name of its own, and opened), *Import a scope…*; a row opens the scope, and its buttons derive option sets from it, duplicate it, remove it. The overview of a database lists them as a block too, each group one step in under its scope |
| a scan result in the overview of a database | the scope chip of the bar of the viewport: no scope, a scope of the type of the scan, or a group of it; what it keeps of the reading beside its name (*Members:Core · 2/7*) ([dmt_impl_ui.md](dmt_impl_ui.md#the-overview-of-a-database)) |
| the page of a scope | what it is (kept under, items, groups, derived or imported from), what it is held against (a plan with several databases chooses which) and what uses it; **its items in the scope's order** (their place, `#`), each with its state and what it finds, under a search and a switch of states, **moved by a handle dragged or by up and down at the end of its row** (`ReorderTable`; shown moved at once, then read again); **the row of its groups** |
| the row of the groups | *All*, each group with how many items it holds, *In no group*: one chosen narrows the items to its own, and shows its buttons (rename or describe, remove). **+** makes a group at once |
| an item | the groups it is in, with a menu ticking them; a cross taking it out of the scope |
| the items shown | put into a group together, or taken out of the group chosen (what the search, the states and the group leave) |
| a field naming a scope (`ScopeRefField`) | the scope, and beside it the groups of it (none ticked: all of it); the reference reads under the field as it is written: *Named Facility:{Masters,Ledgers}* |

Items are added from what was read (a list of names ticked under a search, narrowed to custom, system, N:N tables or to those whose columns were read; kept by logical name with the display name beside it, or by one of the two alone) or by names typed or pasted, one per line. Both forms offer to put what they add into a group.

## Tests

`backend/tests/test_scope.py`: an item found by logical name, display name or both, a display name several share, a missing item; a scope made, changed, held against what was read, renamed, in the graph; duplicated, imported, derived and derived again; groups (membership, an item leaving its groups, a scope named as a text, a group named not removed); the order (a scope kept without ranks ranked as it was added, an item moved before, after, last, a group in the scope's order, an item added last); what is of concern of a check plan. `app/frontend/tests/scope.test.mjs`: names typed read as items, a reference as a text and as the value of a field, the name of a group, what is of concern in words.
