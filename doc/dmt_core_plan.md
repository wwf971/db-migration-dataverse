<!-- A plan, whatever kind it is (a migration plan, a migration check plan): one document kept in versions, working on tables of its own copied in once, depending on what it names by name and tolerating what is not found, resolved each time it is read, frozen by an execution. The shared layer dmt/plan/ and what the two kinds put on it. Any two versions compared, as lines and by what reads its tables, a difference of spacing alone told apart; a version named by an alias. Parent document: dmt_core.md -->

# Plans

The tool has two kinds of plan, and they are built the same way:

| | **migration plan** (移行計画) | **migration check plan** (移行検証計画) |
| --- | --- | --- |
| says | what should happen between a source and a target database, and how | which rows of a source table are looked for in a target table, and how each is judged the same |
| kind, path | `mig-plan`, `/mig-plan/{id}` | `check-plan`, `/check/plan/{id}` |
| its parameters | two database parameters, `source` and `target` | database parameters, any number; migration plans to take rules from (`mig-plan`) |
| what reads its tables (its *users*) | its **table maps** (`tableMapList`) | its **actions** (`actionList`) |
| what runs | operator nodes and actions with dependencies, **computed from it whenever it is read** | its actions, each compiled into its spec |
| its execution | migration execution (`mig-exec`, 移行実行) | migration check execution (`check-exec`, 移行検証実行) |
| the report of an execution | migration execution report (`mig-report`, 移行実行レポート) | migration check execution report (`check-report`, 移行検証実行レポート) |
| its document | [dmt_core_mig_plan.md](dmt_core_mig_plan.md) | [chk_impl.md](chk_impl.md#the-check-plan) |

**What they share is said here once, and lives once in the backend** (`backend/dmt/plan/`; nothing of a migration or a check in it): each kind is a `PlanDocument` and a resolver, and says what is its own through their hooks.

| what | module | section |
| --- | --- | --- |
| one document kept in versions | `plan_document.py` (`PlanDocument`) | [A document in versions](#a-document-in-versions) |
| two of its versions compared: as lines, and what reads its tables matched one to one | `plan_compare.py` (on `dmt/util/doc_diff.py`) | [Two versions compared](#two-versions-compared) |
| its tables: a definition, versions, what it is against its database as read | `plan_table.py` | [The tables of a plan](#the-tables-of-a-plan) |
| a table taken in, changed, moved; what its users read moved | `plan_take.py` | [The tables of a plan](#the-tables-of-a-plan) |
| what it expects of what it names; abnormalities | `plan_depend.py` | [Dependencies](#dependencies) |
| its database parameters followed, every name looked up | `plan_resolve.py` | [Resolving](#resolving) |
| an option set of one parameter written as one of another | `plan_choice.py` | [Option set mappings](#option-set-mappings) |
| what the runs of an execution did; a report as a file | `dmt/run/run_log.py`, `dmt/run/report_file.py` | [dmt_impl_execution.md](dmt_impl_execution.md#what-the-runs-did) |

```text
database (source) ┄┐  parameters: named, typed, bound to an instance, rebound at any time
database (target) ┄┤
                   ▼     a table read there, copied once ┄┄▶ a table of the plan's own (in versions)
plan ─────────── one document in versions: its parameters, its tables and their option sets, its users
     ┆             (each reading a table of the plan and a version of it, a side each, saying what it
     ┆             expects of them), its option set mappings, its options
     ┆  resolved each time it is read: every name looked up; what is not found as expected said, what
     ┆  needs it left out, the rest goes on
     ┆  frozen into a resource of its own by an execution (says which version it came from, follows none of it)
     ▼
execution ────── the plan as it was, run by the engine (dmt_impl_execution.md); its report at any moment,
                 written as a file of its own, read again read only
```

## A document in versions

**A plan is one document kept in versions, as react-doc's asset layer keeps an item** (`PlanDocument`): the item `{id}` holds the versions saved, its head the version read and changed; **every change goes into what is not saved yet** (`{id}.draft`, kind `{kind}-draft`: `{ base, document }`, written in place, never in versions; its document `null` when nothing is changed), so a version stays as it was saved until a person saves into it.

| | api (`{api}`: `mig-plan`, `check/plan`) | does |
| --- | --- | --- |
| a change | any write of the plan | into what is not saved; the plan read is the version read with them (`version.isDirty`) |
| **Save** | `{api}/save { id }` | into the version read, in place. **Refused for a version kept as it was** (locked: an execution was made from it) |
| **Save as a new version** | `{api}/save { id, isNewVersion, note? }` | a new version, the head from then on; the one read before stays as it was. Refused when nothing changed |
| Discard | `{api}/discard { id }` | what is not saved thrown away |
| the versions | `{api}/version/list { id }` | each numbered by its place (1, 2, …), when it was saved, its note, its alias, whether it is read now, whether it is kept as it was |
| **Check out** | `{api}/version/checkout { id, version, isDiscarded? }` | another version made the head: read and changed from then on (its id, `v{number}` or its alias); refused with changes not saved, unless they are thrown away |
| a version read | `{api}/get { id, version }` | that version alone, as it was saved, resolved now: read, never written |
| **an alias** | `{api}/version/alias/set { id, version, alias }` | a version named for people, as a tag names a commit (*as derived*, *reviewed*): the general version system's alias (react-doc `main/doc_page_impl_asset.md#version-aliases`: 1 to 64 characters, one version each, never an id nor `head`; empty takes it away). It changes nothing of the version, so a version kept as it was takes one; a version is named by it wherever a version is named |
| **a version removed** | `{api}/version/remove { id, version }` | taken away for good, its number with it: those after it are numbered one less. Refused for the version read now, for one kept as it was (an execution was made from it), and for the only one |
| **two compared** | `{api}/version/compare { id, before?, after?, context? }` | [Two versions compared](#two-versions-compared); `unsaved` names the plan as read now, its changes not saved included |

- A plan made is its first version; the examples save what they change as a second, and name the two; the migration check plan of each example goes on to four versions (*as derived*, *reviewed*, *after the first run*, the latest a change of spacing alone: [dmt_impl_example.md](dmt_impl_example.md#the-versions-of-the-migration-check-plan)). **The number of a version is its place among them**, so it changes when one before it is removed; what must name one for good names its id (an execution keeps both: the number it says is the one the version had when the execution was made).
- **The scopes of a plan** (`{id}.scope.{scope}`) are kept beside its versions, not in them: a version names a scope by its id, and holds it against what it is given each time.
- **Where a plan stands among the plans of its kind** is kept beside its versions too: `rank` of its draft (`{ base, document, rank? }`), written in place by `{api}/move { id, before?, after? }` and kept whatever is saved, discarded or checked out, so putting plans in order makes no version and no change not saved ([The order of a list](dmt_core.md#the-order-of-a-list)). The plans of each data folder are ordered among themselves; a plan never moved has none and comes after those that have one, in the order the plans were made.
- **A plan opened from a file** (External, [dmt_impl_file.md](dmt_impl_file.md)) is its file: one version, saved into the file (its back kept), refused a new version, locked by no execution.
- **What a plan computes is never kept in it.** A migration plan's operator nodes and actions, a check plan's specs, what is of concern, what is not found as expected: each is computed when the plan is read, so nothing derived goes stale and nothing asks to be derived again. What must not change is frozen by the execution that runs it ([Frozen by an execution](#frozen-by-an-execution)).

## Two versions compared

**Any two versions of a plan are compared, two ways at once** (`dmt/plan/plan_compare.py` on the generic `dmt/util/doc_diff.py`, which knows nothing of a plan), and the reader chooses which to read:

| way | what it answers |
| --- | --- |
| **as lines** | the texts of the two versions (their YAML, keys in the order the document writes them, a text of several lines a block of them) line by line, **as git shows a change**: hunks of the lines kept, taken out and put in, each numbered on the side it is of, what changed inside a line whose words stayed (`text`) |
| **by what reads its tables** | **its actions (a migration plan: its table maps) matched one to one**, as a person would pair them: the same id (`how: id`), else **the same two tables** (another id: made again, `how: key`), else **alike**, the most alike first (`how: alike`: the share of what the two say that both say, from one half on, and only between two of a table in common); each pair said the same, changed, of spacing alone, added or taken out, `isMoved` when it runs at another place, and **what changed of it, key by key** (`changeList`: where, as a path; the value before and after; the pieces of a text changed). The rest of the plan (its name, parameters, tables, mappings, options) is compared the same way (`part`) |

- **The lists of a plan are compared item by item where their items have a key** (`plan_list_key_of`: its tables and parameters by their ids, the columns of a table by their logical names, the rules of an action by their columns, the options of an option set by their values, a mapping by its key), so a column added reads as one column added, never as every column after it moved; a list without one is compared by the places of what stayed alike.
- **A difference of spacing alone is told apart and said, never counted as a change of what the plan says**: a space more, a tab for spaces, an empty line more. A text changed so is `isSpacing`; a pair of items all of whose changes are so is `spacing`, never `changed`; a line put in again with other spacing, and an empty line put in or taken out, are lines of spacing. The app draws them grey, their spaces made visible (`TextDiff` of the kit).
- **It answers data and decides nothing**: where a change is, as a path, and what it was and is; how they are worded and laid out is the app's (`view/VersionCompare.jsx`). **The app lays either way out side by side, to start with** (the version before at the left, the one after at the right, row by row: a line taken out beside the line put in for it, each side numbered; a key's value before beside its value after, under a head saying where it is and what happened to it), **or in one column, as git prints a change** (what was taken out above what was put in); the reader's choice is remembered (uiState `version-compare.layout`), and the same for both ways (`TextDiff` and `DiffColumns` of the kit, one drawing). The same comparison serves the versioned plans of Migration check input ([A versioned plan](chk_impl_input.md#a-versioned-plan)), whose versions are documents of its format.
- **The Rust version answers it the same, answer for answer** (`rust-core/src/doc_diff.rs`, `rust-core/src/plan/compare.rs`): python's `difflib.SequenceMatcher` written again (`dmt-base` `difflib`), the YAML of a version written as `dump_text` writes it (`dmt-base` `yaml_dump_block`, its blocks held to PyYAML's), held to python by a story of the parity tests and by random plans compared both ways.

## Parameters

**A plan depends on its parameters, and what it holds names them by their ids** (`source`, `target`), never by the id of a database: the same plan pointed at another pair of databases is a change of two bindings.

```yaml
- { id: source, type: database, database: ho93…,           # or null: bound to none (said, and kept)
    connection: ho93… | pool: …,                            # a check plan: what it is reached through when it runs
    tableScope: { holder: ho93…, scope: ho9a…, groupList: [ho9b…] },   # optional: which of its tables are of concern
    choiceScope: { from: tables, kind: both } }             # optional: which of its option sets
```

- **What is offered of a database parameter are its definitions** (`definition_merge`): the plan's own tables assumed to be in it, over the active reading of its database ([The active reading](dmt_core_database.md#the-active-reading)), a table of the plan winning over one of the same name read; narrowed to what is **of concern** by the scopes it names ([dmt_core_scope.md](dmt_core_scope.md#of-concern)). What is chosen there is copied into the plan when something is made of it. A plan reads no database itself.
- **Bound anew at any time** (`{api}/param/set`): the parameter keeps its type and its scopes (a scope is a set of names); the tables of the plan stay its own and are held against the database bound now.
- A parameter something of the plan uses (a table assumed to be in it, a mapping) is not removed. A migration plan has exactly its two, `source` and `target`; source and target are what the plan says of its databases, never something a database says of itself, and one database may be both.

## The tables of a plan

**What a plan works on is a table of its own, never a table of a database** (`plan_table.py`). A table is a description of what is expected to be somewhere: its logical name, its display name, its entity set, its columns, in the neutral form a reading has them ([dmt_impl_schema.md](dmt_impl_schema.md)). So a plan can be written before the table exists (a table the migration will make in the target is migrated into, and checked, all the same), and a database read again changes nothing of the plan until a person takes it.

```yaml
tableList:
  - { id: t1, param: source,     # the parameter it is assumed to be in: where its rows are read (or written)
      from: { kind: reading, database: ho93…, databaseName: Legacy, param: source, table: new_memberbasic, item, versionId, timeRead, time },
      versionList: [{ number: 1, time, note: copied, definition: { logical: new_memberbasic, name, entitySet, primaryId, columnList: […] } }] }
  - { id: t2, param: target, from: { kind: table, table: t1, tableName: 会員基本情報, version: 1, time },   # a copy: not in Cloud yet
      versionList: [{ number: 1, … }, { number: 2, note: renamed for Cloud, definition: { logical: new_member, … } }] }
choiceList:                      # the option sets their columns use, copied with them
  - { param: source, name: new_contactmethod, isGlobal, optionList, from: { kind: reading, database, … } }
```

| | |
| --- | --- |
| **copied in once** | from a database as read (`from: { kind: reading }`), from a table of a migration plan (`kind: mig-plan`: as its head version holds it), from another table of the plan (a version of it: `kind: table`), from a file (`kind: file`), or written new (`kind: new`). **Where it came from is said, never followed**: no edge, nothing to break when its original changes or goes |
| **assumed to be in a database parameter** | `param`: the database bound to it is where its rows are read or written when the plan runs, **whether it has the table yet or not**; not necessarily the database it was copied from (a copy of a source table assumed to be in the target). A parameter holds one table of a logical name (a lookup finds the table it refers to by its name there) |
| **kept in versions** | `versionList`, numbered by their place. **Only the latest is changed** (`{api}/table/set`, `/table/column/set`, `/table/column/remove`); the others are kept as they were. A new version is the latest copied, or copied again from its database as read (`{api}/table/version/add { isRead, isMoved? }`) |
| **read by its users, a version each** | a side of a user (an action, a table map) names a table and a version (`{ table, version }`). **Moved to another version or another table** (`{api}/table/use`, `{api}/depend/rebind`, or the user written anew), what the user expects of its columns stays with it and is held against what it reads then: what differs is an abnormality ([Dependencies](#dependencies)) |
| **held against its database as read** | each time the plan is resolved, every table read is looked for by its logical name in the active reading of its database (`table_difference`): not there is `table-not-read` (not made yet, or not read since), there with other columns `table-differs`; **nothing is left out for it**. Copied again, it is a new version its users are moved to |

A side of a user may be written, before it is taken into the plan (`plan_take.py`):

| written | the side reads |
| --- | --- |
| `{ table, version? }` | a table of the plan and that version (none said: the latest) |
| `{ param, table }` | the table of that logical name the plan has in the parameter, else copied from the database the parameter is bound to, as read |
| `{ param, copyOf: source }` | a copy of the table the other side reads, assumed to be in the parameter (a table the migration will make there) |
| `{ param, from: { param \| database, table } }` | a copy of another database as read |
| `{ param, definition }` | a table written whole |

- A table copied brings **the option sets its columns use** (`choiceList`, by parameter); the tables its lookups refer to are copied too when what reads them needs them (a check comparing a lookup by its records).
- **A table is not removed while a user reads it**, nor a parameter while a table is assumed to be in it. Moving a table to another parameter (`{api}/table/set { param }`) moves where it is read.

## Dependencies

**Everything a plan takes from outside is named, and held against what is found each time the plan is resolved, never followed by identity alone** (`plan_depend.py`; the principle: [dmt_core_principle.md](dmt_core_principle.md#the-model), *Depend by name*):

| what | named by | what is expected of it |
| --- | --- | --- |
| a parameter | its id in the plan, its type | bound to an instance of its type, rebound at any time, or to none |
| a table of the plan | by a user: its id and the version read (`{ table, version }`); by a lookup: its logical name, among the tables of its parameter | its logical name and display name (`expect.{side}.table`); against its database as read, by its logical name |
| a column | its logical name: in a column entry, a key, a rule, a condition | its display name, its type, its option set, the tables a lookup refers to (`expect.{side}.column.{logical}`) |
| an option set | its name, among the plan's of the parameter | — |
| what another plan holds | a migration plan parameter of a check plan: a table map by its id, an option set mapping by its key | — |

- **What a user expects is written by the plan whenever the user is written** (`expect_update`): a column named anew is expected as the table it reads has it then; a column named before keeps what was expected of it **whatever table or version the user reads now**, so a change is said until a person accepts it; a column no longer named is dropped. Nobody writes it by hand.
- **What is not found as expected is an abnormality** (`abnormal`: `{ kind, effect, message, param, side, tableId, table, version, column, expected, found? }`, and who meets it: `action, actionName` or `map, mapName`), said as a warning of the plan, never an error. Its **effect** says what is left out:

  | kind | effect |
  | --- | --- |
  | `binding-none`, `binding-missing`, `through-missing` (a parameter bound to nothing, to what is gone, reached through nothing) | `run`: what reads through it resolves still (against the plan's tables), and does not run |
  | `table-missing` (a user naming a table the plan does not hold), `version-missing`, `table-map-missing` | `action`: the user is left out (an action of a check, a table map of a migration). A table a lookup refers to that is not among the tables of its parameter: `rule` |
  | `column-missing` | `rule`: the part naming it is left out (a rule of a check, a column entry of a table map), the rest goes on; of a key, or of a condition of the rows checked, `action` |
  | `choice-missing`, `choice-map-missing` | `rule` |
  | `table-changed` (a user reads a table of another logical name than it was written for), `column-changed` (another type, option set, tables referred to) | `none`: still read, said |
  | `scope-missing` (a scope gone, or keeping nothing) | `none`: it narrows nothing |
  | `table-not-read`, `table-differs` | `none`: said; read from there when the plan runs |

  `{api}/get` answers them as `dependList`, each thing once with whoever meets it (`abnormality_group_list(list, who)`, `who`: `action` or `map`), and each user its own (`isLeftOut`, `leftOutWhy`). **A plan runs with what is not left out** (`isRunnable`: no error, and something that runs); what was left out is frozen with the execution and said by it.

- **A person processes them** (`{api}`: `mig-plan`, `check/plan`):

  | | api |
  | --- | --- |
  | another instance bound to the parameter | `{api}/param/set` |
  | the users reading a table pointed at another table of the plan or another version of it, or at another column wherever they name it | `{api}/depend/rebind { id, table, to?, version?, column?, side? }`; moved to one of its versions: `{api}/table/use` |
  | what is found taken as expected (of a user, of those reading a table, of all) | `{api}/depend/accept` (`{ action? }` of a check plan, `{ map? }` of a migration plan, `{ table? }`) |
  | what names a column that is gone dropped (not of a key, not of a condition: those change in their own form) | `{api}/depend/drop { id, table, column, side? }` |
  | the table changed where it is (a column put back, renamed) | `{api}/table/column/set`, `{api}/table/set` |
  | the table copied again from its database as read, as a new version its users read | `{api}/table/version/add { id, table, isRead: true, isMoved: true }` |
  | an option set copied into the plan from its database as read | `{api}/choice/copy { id, param, choiceList }` |
  | **localized**: what the plan still takes from a parameter copied into it, no user changing | `{api}/localize { id, param, choiceList?, isScopeTaken? }`: of a database (its tables are the plan's already), the option sets its tables use that it lacks and the scopes it is narrowed by; of a migration plan parameter of a check plan, the rules taken from its table maps written into the actions and its option set mappings copied into the check plan ([chk_impl.md](chk_impl.md#dependencies)) |

## Resolving

**Resolving a plan follows every name and compiles what runs** (`PlanResolver` of `plan_resolve.py`; the check's `PlanResolver` of `check_plan.py` and the migration's `MapResolver` of `mig_plan.py` on top of it): its database parameters followed, its own tables looked up, what each user expects held against what it reads, every table held against its database as read, then what is the kind's own (a check plan's actions into their specs; a migration plan's table maps into operator nodes and actions: [How it runs](dmt_core_mig_plan.md#how-it-runs)). `{api}/get` answers the plan as written and as resolved, with the problems met and what is not found as expected.

What cannot be resolved is a **problem**, never an exception: `{ level: error | warning | note, where, message, abnormal? }`. **An error is what the plan says wrongly itself** (a condition of no operator, a key of no column, a column entry of no process, a mapping of its own that is not there) and keeps it from running (`isRunnable`, `runnableWhy`); **what is not found as expected is an abnormality** ([Dependencies](#dependencies)), a warning: what needs it is left out, the rest runs. The rest of the plan is still resolved and drawn.

## Option set mappings

**An option set mapping writes an option set of one database parameter as one of another, value to value** (`plan_choice.py`): a migration plan writes the values of a column through one; a check plan judges a column through one, or takes one of a migration plan given to it.

```yaml
choiceMapList:
  - key: listing-status
    name: Listing status
    source: { param: source, choice: new_listingstatus }   # an option set of the plan (a global name, or a local one)
    target: { param: target, choice: new_status }
    optionList:                                            # value of the source → value of the target; null: written empty
      - { source: 1, target: 10 }
      - { source: 3, target: null }
    onMissing: fail                                        # a value the list lacks: fail (the record fails) | null | keep
```

- It is made from two option sets **as they are defined** (the plan's own, copied with its tables), never from nothing; its pairs are proposed by value, then by label (`{api}/choice/propose`).
- A global option set is usually mapped once, and every column using it names the mapping; a local one is often mapped by the column itself (`choiceMapInline` of a table map, the shape of a mapping without its two sides).
- A mapping a column names is not removed. An option set it names that is not defined any more is said, and the mapping still works.

## Frozen by an execution

**An execution freezes its plan into a resource of its own** (`{exec}.frozen`: kind `mig-plan-frozen` or `check-plan-frozen`), which depends on nothing of the plan:

| | |
| --- | --- |
| `from` | **where it came from, said and never followed**: `{ plan, planName, versionId, versionNumber, versionCount, isUnsaved, timeSaved }`. The plan changed, checked out at another version or removed changes nothing of it; **the graph has no edge from an execution to a plan** |
| `document` | the plan as a document as it was read (with its changes not saved, when there were: `isUnsaved`), its own tables and option sets in it: a plan on its own |
| `view` | the plan as `{api}/get` answered it then (`isFrozen`): what the app draws of it, read only, as a document or as its scenes |
| what runs | the migration plan: what it compiled to (`compiled`: operator nodes, actions, groups); the check plan: its parameters and every action's spec |
| `leftOutList`, `dependList`, `problemList` | what was left out of the run and why, and what was said |

A plan with an error is not frozen, nor one with nothing to run. **The version an execution is made from is kept as it was from then on** (locked), so what the execution says it came from stays what it came from: the plan is saved as a new version after it. Run with changes not saved, an execution says so (`isUnsaved`) and locks nothing; the app asks first whether to save them. The executions themselves: [dmt_core_mig_exec.md](dmt_core_mig_exec.md), [chk_impl.md](chk_impl.md#the-execution).

## Tests

`backend/tests/test_mig_plan.py` (the migration plan as a document: versions, its tables, its maps, what is not found as expected, what it compiles to, frozen by an execution), `backend/tests/test_check_depend.py` (the same of a check plan), `backend/tests/test_pipeline.py` (a migration plan made, run, its report), `backend/tests/test_mig_report.py` (a migration execution report at any moment and as a file), `backend/tests/test_check_input_version.py` (two versions compared as lines and as matched items, spacing told apart: `TestDiff`; the versions of a check plan named and compared: `TestReadByTheCheck`).
