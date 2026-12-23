<!-- Migration check (chk): whether the rows of a source table are in a target table, and the same. Check actions as functions, the migration check plan (one document kept in versions, built as every plan is (dmt_core_plan.md): a series of actions on the parameters it depends on by name and on tables of its own, each copied in once, assumed to be in a database parameter and kept in versions; the tables and option sets of concern of each parameter through scopes, actions added for pairs of tables; what is not found as expected tolerated, processed, localized), the migration check execution (a plan frozen into a resource of its own and run in batches, each by the workers it hires; what its runs did told from its journal; one derived from another, checking again the rows of some outcomes it found), the migration check execution report (at any moment of an execution, and written as a file of its own with the plan as frozen and the execution as it was, each as asked; read again, read only), the tool of the app. The root of the documents chk_impl_{part}.md. Parent document: dmt_impl.md -->

# Migration check: Design

**Migration check**, the **post-migration check** (移行検証; `check` in ids, paths and apis, `chk` in the names of its documents; called *data check* before), answers one question about two tables once rows have been moved from one to the other: **is every row of the source in the target, and the same?** It is a tool of its own beside the migration ([The tools](dmt_impl_ui.md#the-tools)) and an executable of its own, `MigrationCheck` ([Build targets](dmt_impl_build.md#build-targets)): it only reads the two databases, and what it finds is data a person exports and shows.

```text
database (source) ┄┐  parameters: what the plan depends on, by name and type, each bound to an
database (target) ┄┤  instance (a database with what it is reached through; optionally migration
mig-plan ┄┄┄┄┄┄┄┄┄┄┤  plans to take rules from), rebound at any time; what it takes localized
                   ▼     a table read there copied once ┄┄▶ a table of the plan's own
check-plan ──── one document in versions: its tables (each assumed to be in a database parameter,
     ┆            kept in versions), actions, each reading one table of the plan and one other, a
     ┆            version of each (which rows · how a row finds its row: a query answering one
     ┆            row of the target · how each column is judged the same), each saying what it
     ┆            expects of what it reads
     ┆  frozen into a resource of its own (says which version it came from, follows none of it)
     ▼
check-exec ──── the plan as it was, run in batches of ranges of ids; per row an outcome; its runs journaled
     │  ┆  derived once: the rows of some outcomes it found, a set per action ┄┄▶ check-exec (its plan narrowed)
     │  complete (its item)  ·  at any moment (written as a file)
     ▼
check-report ── the receipt of every action, the runs, their log, every error met
     ┆  a file of its own: the report, the plan as frozen and the execution as it was, as asked
     ▼
a report read again (External or imported): read only, says where it came from, follows none of it
```

| concept | what it is | where |
| --- | --- | --- |
| **check action** | one check of one pair of tables, **a function of its parameters** answering a **receipt** | [chk_impl_action.md](chk_impl_action.md) |
| **migration check plan** (移行検証計画) | a series of actions, each fully said, on the parameters it depends on by name and the tables it holds of its own; **one document kept in versions**, built as every plan is ([dmt_core_plan.md](dmt_core_plan.md)) | [below](#the-check-plan) |
| **table of a plan** | what an action checks: a table **copied into the plan once** (from a database as read, another table of the plan, a file, or written new), **assumed to be in a database parameter** whether that database has it yet or not, **kept in versions** | [below](#the-tables-of-a-plan) |
| **migration check execution** (移行検証実行) | a plan **frozen into a resource of its own** and run; survives a pause and a killed process | [below](#the-execution) |
| **derived migration check execution** (派生した移行検証実行) | an execution made once of another: **the rows of some outcomes it found, checked again**, gathered across its batches into a set of rows per action, in the plan it froze narrowed to them; an execution like any other, saying where it came from and following none of it | [below](#a-derived-execution) |
| **migration check execution report** (移行検証実行レポート) | what an execution found, at any moment of it: the receipt of every action, its runs, the log of what they did, every error met; an item under the execution once it is complete | [below](#the-report) |
| **report file** | a report written as a file of its own, with the plan as frozen and the execution as it was each as asked; read again as a resource of its own, read only | [below](#a-report-as-a-file) |
| **input pack** | what other people wrote with **Migration check input** (plans, kept in versions or single, actions as resources of their own, scopes, option set mappings, in a format of its own, fixed), read here: a new plan per plan of the pack (of a versioned plan, one in as many versions), or its actions into a plan | [chk_impl_input.md](chk_impl_input.md#read-by-the-migration-check) |
| **Migration check execution tool** (移行検証実行ツール) | **a tool of its own, apart from this one** (Rust, a window of Tauri; one file, `MigrationCheckExec`), for the machine the check is run on: it reads a plan file of the input format, runs its actions one by one at a person's press, and writes an output folder whose results each say the hash of the plan they came from; it keeps nothing. **It runs an action as this document says one is run**: its core is a second writing of the actions, the operators and the comparisons, held against this one row by row | [chk_impl_exec_tool.md](chk_impl_exec_tool.md), its folder [chk_impl_exec_tool_output.md](chk_impl_exec_tool_output.md) |

**It is independent of the migration and built on its model.** A migration check plan needs no migration plan: two databases with a reading of their tables are enough, and its rules are its own. Given a migration plan (a `mig-plan` parameter), an action takes its rules from a table map by reference, so *what the migration writes* and *what the check expects* are said once. Nor is it the preflight of a migration (the actions a migration plan runs before its records: whether a connection answers, whether the tables are as the plan says) or its *Counts after* ([How it runs](dmt_core_mig_plan.md#how-it-runs)): those are a migration's own, and none of them is called a check. It is also not the comparison a migration execution makes of its own records ([dmt_core_mig_exec.md](dmt_core_mig_exec.md#a-record): created, the same, a conflict): that one judges what a run wrote, as it writes; the migration check reads both sides afterwards, whoever wrote them (a migration of this tool, another tool, a person), and works between any two databases read.

| part | where | document |
| --- | --- | --- |
| the ETL operators: pipelines, values compared, row filters | `dmt/etl/` | [dmt_impl_etl_ops.md](dmt_impl_etl_ops.md) |
| the actions and their rules; a set of rows an action reads | `dmt/check/check_action.py`, `check_rule.py`; `check_row_set.py` | [chk_impl_action.md](chk_impl_action.md) |
| a column compared through steps: an expression of comparisons, values of two types, the records a lookup refers to | `dmt/check/check_pipeline.py` | [chk_impl_pipeline.md](chk_impl_pipeline.md) |
| what every plan shares: one document in versions, its tables, what it depends on, resolving, option set mappings | `dmt/plan/` | [dmt_core_plan.md](dmt_core_plan.md) |
| the plan: its document (a `PlanDocument`), resolving its actions | `dmt/check/check_plan.py` | [below](#the-check-plan) |
| what its actions name, and what a migration plan gives them | `dmt/check/check_depend.py` (on `dmt/plan/plan_depend.py`) | [below](#dependencies) |
| the execution and the report | `dmt/check/check_exec.py`; Rust: `rust-check/src/exec.rs` (an action as frozen read by `spec.rs`, run by rust-common/check), `receipt.rs` | [below](#the-execution) |
| an execution derived from another | `dmt/check/check_derive.py` | [below](#a-derived-execution) |
| what the runs did: runs, the log, the errors | `dmt/check/check_log.py` (a teller of `dmt/run/run_log.py`); Rust: `rust-check/src/teller.rs` (of `rust-core/src/run/run_log.rs`) | [below](#what-the-runs-did) |
| a report as a file, and reports read from files | `dmt/check/check_report.py` (a `ReportSpec` of `dmt/run/report_file.py`; Rust: `rust-check/src/report.rs` on `rust-core/src/run/report_file.rs`) | [below](#a-report-as-a-file) |
| batches by ranges of ids, or by groups of the ids of a set | `dmt/run/id_range.py` | [below](#batches) |
| the graph | `dmt/check/check_graph.py` | [below](#as-resources) |
| the apis, the command line | `dmt/api/api_check.py`, `dmt/cli.py` | [below](#the-apis) |
| the tool | `app/frontend/src/view/Check*.jsx` (the tables: `CheckPlanTable.jsx`; reports: `CheckReport.jsx`, what the runs did: `CheckRunLog.jsx`), `check-data.js`, `graph/check-plan-scenes.js`, `graph/check-plan-scene-edit.js` | [chk_impl_ui.md](chk_impl_ui.md) |
| the execution tool: a plan file run on the machine of the check, by itself | `rust-check-exec/` (Rust: `core/`, the window `app/`) | [chk_impl_exec_tool.md](chk_impl_exec_tool.md) |

## The check plan

The **migration check plan**. What every plan shares (one document in versions, its tables, what it depends on, resolving it, option set mappings) is said once in [dmt_core_plan.md](dmt_core_plan.md); what follows is the check plan's own, with its apis.

**A plan is one document: its parameters, its tables and the option sets their columns use, its actions, its option set mappings and its options.** One item of the workspace object (kind `check-plan`, JSON: a plan of hundreds of actions is written on every change), with its changes not saved beside it ([A document in versions](#a-document-in-versions); [As resources](#as-resources)). Whatever it checks is in it: exported as a file ([dmt_impl_file.md](dmt_impl_file.md)), it is a plan on its own.

```yaml
# {id}: kind check-plan, format dmt.check-plan/3
name: Legacy against Cloud
paramList:                       # what it depends on, by name and type: bound to an instance (or to none: null)
  - { id: source, type: database, database: ho93…, connection: ho93…,    # or pool: …; neither: the connection the database is bound to
      workerPerConnection: 2,                                             # optional: each connection works so many times at once (its workers)
      tableScope: { holder: ho93…, scope: ho9a…, groupList: [ho9b…] },   # optional: which of its tables are of concern
      choiceScope: { from: tables, kind: both } }                         # optional: which of its option sets
  - { id: target, type: database, database: ho94… }
  - { id: migration, type: mig-plan, plan: ho95… }                        # optional: a migration plan to take rules from
tableList:                       # its own tables (#the-tables-of-a-plan): copied in once, following nothing
  - { id: t1, param: source,     # the database parameter it is assumed to be in: where its rows are read
      from: { kind: reading, database: ho93…, databaseName: Legacy, param: source, table: new_memberbasic, item, versionId, timeRead, time },
      versionList: [{ number: 1, time, note: copied, definition: { logical: new_memberbasic, name, entitySet, primaryId, columnList: […] } }] }
  - { id: t2, param: target, from: { kind: table, table: t1, tableName: 会員基本情報, version: 1, time },   # a copy: not in Cloud yet
      versionList: [{ number: 1, … }, { number: 2, note: renamed for Cloud, definition: { logical: new_member, … } }] }
choiceList:                      # the option sets their columns use, copied with them
  - { param: source, name: new_contactmethod, isGlobal, optionList, from: { kind: reading, database, … } }
option: { batchSize: 1000, pageSize: 500, maxConcurrency: 4, sampleMax: 100, retryMax: 3, workerCheckMaxSec: 120 }
actionList:                      # in the order they run (chk_impl_action.md#an-action-as-it-is-written)
  - { id: a1, kind: row-compare, source: { table: t1, version: 1 }, target: { table: t2, version: 2 }, …,
      expect: { source: { table: { logical, name }, column: { new_name: { name, type, choice?, targetList? } } }, target: … } }
choiceMapList:                   # the option set mappings of its own
  - { key: contact-method, name: 連絡方法, source: { param, choice }, target: { param, choice }, optionList, onMissing, from? }
```

### A document in versions

**A plan is kept in versions, as react-doc's asset layer keeps an item** (`CheckPlan` of `check_plan.py`): the item `{id}` holds the versions saved, its head the version read and changed; **every change goes into what is not saved yet** (`{id}.draft`, kind `check-plan-draft`: `{ base, document }`, written in place, never in versions; its document `null` when nothing is changed), so a version stays as it was saved until a person saves into it.

| | api | does |
| --- | --- | --- |
| a change | any write of the plan (`check/plan/update`, `/param/set`, `/action/*`, `/choice/*`, `/localize`, `/depend/*`) | into what is not saved; the plan read is the version read with them (`version.isDirty`) |
| **Save** | `check/plan/save { id }` | into the version read, in place (the asset layer's save in place). **Refused for a version kept as it was** (locked: an execution was made from it) |
| **Save as a new version** | `check/plan/save { id, isNewVersion, note? }` | a new version, the head from then on; the one read before stays as it was. Refused when nothing changed |
| Discard | `check/plan/discard { id }` | what is not saved thrown away |
| the versions | `check/plan/version/list { id }` | each numbered by its place (1, 2, …), when it was saved, its note, its alias, whether it is read now, whether it is kept as it was |
| **Check out** | `check/plan/version/checkout { id, version, isDiscarded? }` | another version made the head: read and changed from then on (its id, `v{number}` or its alias); refused with changes not saved, unless they are thrown away |
| a version read | `check/plan/get { id, version }` | that version alone, as it was saved, resolved now: read, never written |
| **an alias** | `check/plan/version/alias/set { id, version, alias }` | a version named for people (the general version system's alias): it changes nothing of the version |
| **a version removed** | `check/plan/version/remove { id, version }` | taken away for good, its number with it: those after it are numbered one less. Refused for the version read now, for one kept as it was (an execution was made from it), and for the only one |
| **two compared** | `check/plan/version/compare { id, before?, after?, context? }` | as lines, and its actions matched one to one, a difference of spacing alone said apart ([Two versions compared](dmt_core_plan.md#two-versions-compared)); `unsaved`: the plan as read now |

A plan made is its first version (`check/plan/create`); the examples keep theirs in four versions as a person made them, named (*as derived*, *reviewed*, *after the first run*), so a comparison of any two shows each way two versions differ ([dmt_impl_example.md](dmt_impl_example.md#the-versions-of-the-migration-check-plan)). A plan made of a versioned plan of an input pack has as many versions as it, each with its alias and note ([Read by the Migration check](chk_impl_input.md#read-by-the-migration-check)). **The scopes of a plan** (`{id}.scope.{scope}`) are kept beside its versions, not in them: a version names a scope by its id, and holds it against what it is given each time. The number of a version is its place among them: it changes when one before it is removed.

### The tables of a plan

**What an action checks is a table of the plan's own, never a table of a database** (`dmt/plan/plan_table.py`, shared with the migration plan: [The tables of a plan](dmt_core_plan.md#the-tables-of-a-plan)). A table is a description of what is expected to be somewhere: its logical name, its display name, its entity set, its columns (in the neutral form a reading has them: [dmt_impl_schema.md](dmt_impl_schema.md)). So a check can be written before the table it checks exists (a table the migration will make in the target), and a database read again changes nothing of the plan until a person takes it.

| | |
| --- | --- |
| **copied in once** | from a database as read (a table of the active reading of the database of a parameter, or of another database: `from: { kind: reading }`), from a table of a migration plan given to the plan (as its head version holds it: `kind: mig-plan`), from another table of the plan (a version of it: `kind: table`), from a file (`kind: file`), or written new (`kind: new`). **Where it came from is said, never followed**: no edge, nothing to break when its original changes or goes |
| **assumed to be in a database parameter** | `param`: the database bound to it is where its rows are read when the plan runs, **whether it has the table yet or not**; not necessarily the database it was copied from (a copy of a source table assumed to be in the target). A parameter holds one table of a logical name (a lookup finds the table it refers to by its name there) |
| **kept in versions** | `versionList`, numbered by their place. **Only the latest is changed** (its names, its columns: `check/plan/table/set`, `/column/set`, `/column/remove`); the others are kept as they were. A new version is the latest copied, or copied again from its database as read (`check/plan/table/version/add { isRead }`) |
| **read by actions, a version each** | a side of an action names a table and a version (`{ table, version }`). **Moved to another version or another table** (`check/plan/table/use`, `check/plan/depend/rebind`, or the action written anew), what the action expects of its columns stays with it and is held against what it reads then: what differs is an abnormality ([Dependencies](#dependencies)) a person processes |
| **held against its database as read** | each time the plan is resolved, every table an action reads (or a lookup refers to) is looked for by its logical name in the active reading of its database (`table_difference`): not there is `table-not-read` (not made yet, or not read since), there with other columns `table-differs`; **nothing is left out for it** (it is read from there when the plan runs, and a reading may be old). Copied again, it is a new version its actions are moved to |

- **An action made takes its tables into the plan** (`side_take` of `dmt/plan/plan_take.py`): a side naming `{ param, table }` reads the table of that logical name the plan has in the parameter, or copies it from the database of the parameter as read; `{ param, copyOf: source }` is a copy of the table the other side reads, assumed to be in the parameter; `{ param, from: { param | database, table } }` a copy of another database as read; `{ param, definition }` written whole. A table copied brings **the option sets its columns use** (`choiceList`, by parameter), and **the tables its lookups compared by their records refer to** are copied too when the database has them (`_referred_take`).
- **A table is not removed while an action reads it**, nor a parameter while a table is assumed to be in it. Moving a table to another parameter (`check/plan/table/set { param }`) moves where its actions read it.
- **A plan of the format before** (`dmt.check-plan/2`: an action naming `{ param, table }` of the definitions of a parameter, some localized into it) is read as one holding its tables (`document_upgrade`): each table an action named taken in as it read it then (the copy localized into it, else its database as read, else what its actions expected of it), its actions reading the first version.

### Dependencies

**Everything a plan takes from outside is named, and held against what is found each time the plan is resolved, never followed by identity alone** (`dmt/plan/plan_depend.py`, shared: [Dependencies](dmt_core_plan.md#dependencies); what an action names, `dmt/check/check_depend.py`; the principle: [dmt_core_principle.md](dmt_core_principle.md#the-model), *Depend by name*):

| what | named by | what is expected of it |
| --- | --- | --- |
| a parameter | its id in the plan (`source`), its type | bound to an instance of its type, **changed to another of the same type at any time** (`check/plan/param/set`), or to none |
| a table of the plan | by an action: its id and the version read (`{ table, version }`); by a lookup: its logical name, among the tables of its parameter | its logical name and display name (`expect.{side}.table`); and against its database as read, by its logical name ([The tables of a plan](#the-tables-of-a-plan)) |
| a column | its logical name, in a rule, a key or an expression rows are found by, a condition of an action | its display name, its type, its option set, the tables a lookup refers to (`expect.{side}.column.{logical}`) |
| an option set | its name, among the plan's of the parameter | — |
| a table map, an option set mapping of a migration plan | the id of the map, the key of the mapping, of a `mig-plan` parameter | — |

- **The tables of a plan are its own**: an action is resolved against them alone, never against a reading. **What a form offers of a database parameter** is its definitions: the plan's tables assumed to be in it over the active reading of its database (`definition_merge`: a table of the plan wins over one of the same name read), narrowed to what is [of concern](#of-concern); what is chosen there is copied into the plan when an action is made of it.
- **What an action expects is written by the plan** whenever the action is written (`expect_update`): a column named anew is expected as the table it reads has it then; a column named before keeps what was expected of it **whatever table or version the action reads now**, so a change is said until a person accepts it; a column no longer named is dropped. Nobody writes it by hand.
- **What is not found as expected is an abnormality** (`abnormal`, `{ kind, effect, message, param, side, tableId, table, version, column, expected, found?, changeList? }`), said as a warning of the plan, never an error:

  | kind | effect: what is left out |
  | --- | --- |
  | `binding-none`, `binding-missing`, `through-missing` (a parameter bound to nothing, to what is gone, reached through nothing) | `run`: its actions resolve still (against the plan's tables), and are not run |
  | `table-missing` (an action naming a table the plan does not hold), `version-missing`, `table-map-missing` | `action`: the action is left out. A table a lookup refers to that is not among the tables of its parameter (`isReferred`): `rule` |
  | `column-missing` | `rule`: the rule is left out, the others compared; of how rows are found (a key, an expression) or of a condition of the rows checked, `action` |
  | `choice-missing` (the labels of an option set compared by label), `choice-map-missing` (a mapping of a migration plan) | `rule` |
  | `table-changed` (the action reads a table of another logical name than it was written for), `column-changed` (another type, option set, tables referred to) | `none`: compared still, said |
  | `scope-missing` (a scope gone, or keeping nothing) | `none`: it narrows nothing |
  | `table-not-read`, `table-differs` (a table of the plan not in its database as read, or there with other columns) | `none`: said; read from there when the plan runs |

  `check/plan/get` answers them as `dependList`, each thing once with the actions meeting it (`abnormality_group_list`), each action its own (`isLeftOut`, `leftOutWhy`, `resolved.leftOutList`). **A plan runs with what is not left out** (`isRunnable`: no error, and an action that runs); what was left out is frozen with the execution and said by it.
- **A person processes them**:

  | | api |
  | --- | --- |
  | another instance bound to the parameter | `check/plan/param/set` (the parameter keeps its type; its scopes are kept, a scope being a set of names) |
  | the actions reading a table pointed at another table of the plan or another version of it, or at another column wherever they name it (rules, key, conditions) | `check/plan/depend/rebind { id, table, to?, version?, column?, side? }`; the actions of a table moved to one of its versions: `check/plan/table/use { id, table, version, actionList?, side? }` |
  | what is found taken as expected (of an action, of the actions reading a table, of all) | `check/plan/depend/accept { id, action?, table? }` |
  | the rules of a column that is gone dropped (not of a key, not of a condition: those change in their own form) | `check/plan/depend/drop { id, table, column, side? }` |
  | the table changed where it is (a column put back, renamed) | `check/plan/table/column/set`, `check/plan/table/set` |
  | the table copied again from its database as read, as a new version its actions read | `check/plan/table/version/add { id, table, isRead: true, isMoved: true }` |
  | a table a lookup refers to, an option set a rule needs, copied into the plan from its database as read | `check/plan/table/add { id, param, copyFrom: { param, table } }`, `check/plan/choice/copy { id, param, choiceList }` |
  | **localized**: what the plan still takes from a parameter copied into it, **no action changing** | `check/plan/localize { id, param, choiceList?, isScopeTaken? }`: of a database (its tables are the plan's already), the option sets the plan's tables use that it lacks, and the scopes of the database it is narrowed by; of a migration plan, the rules and the way rows are found taken from its table maps written into the actions, and its option set mappings a rule goes through copied into the plan (the migration plan used by nothing then) |

### Parameters

**A plan depends on its parameters, and its actions name them by their ids**, never by the id of a database: the same plan pointed at another pair of databases is a change of two bindings ([Dependencies](#dependencies)).

| parameter | what it gives |
| --- | --- |
| `database` | a database instance: where the tables of the plan assumed to be in it are read, what is offered to copy into the plan ([those of concern](#of-concern)), and **what it is reached through when the plan runs**: a connection, or a pool (its accounts worked side by side); none said: the connection the database is bound to. That is its [workers](#workers): each connection once at a time, or `workerPerConnection` times (1 to 16; not said: once, or as its pool says) |
| `mig-plan` | a migration plan (`{ id, type: mig-plan, plan }`): its table maps (how rows are matched, how every column is processed) and its option set mappings, for the actions to take by reference, as its head version holds them |

- **What is offered of a database parameter are its definitions**: the plan's own tables assumed to be in it, over its active reading, every table as it was read last (the head of each canvas, joined) and the option sets as scanned last (`DatabaseObject.reading_active()`, [The active reading](dmt_core_database.md#the-active-reading)), narrowed to what is [of concern](#of-concern). A plan reads nothing itself; to see the database as it is now, it is read again on its page, and the tables of the plan say how they differ from it ([The tables of a plan](#the-tables-of-a-plan)).
- A plan made **from a migration plan** (`check/plan/create { migPlan }`) gets its two databases and the migration plan as parameters `source`, `target`, `migration`, and an action per table map that can be checked, each taking its rules by reference, its two tables copied into the plan from the migration plan's.
- A parameter something of the plan uses (an action's rules, a mapping, a table assumed to be in it) is not removed; one bound to nothing is kept, and said.

### A plan made of other plans

**A plan may be made of actions of others** (`check/plan/compose`, `dmt/check/check_plan_compose.py`): chosen from any of the plans of the workspace, in the order a person puts them, each under a name of its own. **The plans they come from are read as they are now, never followed and never changed**: the new plan holds everything its actions read, and its note says where they came from.

| what goes with an action | in the new plan |
| --- | --- |
| its databases | a database read from is the parameter `source`, one looked into `target` (`source2`, … when the plans read several), reached as the plan it came from reaches it. Plans of one database share its parameter. `bindingList` points what they read at another database |
| its tables | once each, at the version it reads. **Two plans describing one table differently: two versions of it**, each action reading the one it was written against (said) |
| the option sets its columns use, the tables its lookups by record refer to | once each; one the plans describe differently is the first's (said) |
| its option set mappings | once each; two of one key holding something else are two |
| a migration plan it takes rules from | a parameter `migration`: still by reference |
| the options of the plans | where they differ, those of the first (said) |

What narrows a parameter (its scopes) is not taken: it says what was of concern to another plan. An example's actions are joined with those of the same example alone ([Example data is isolated](dmt_core.md#example-data-is-isolated)).

### Of concern

**A plan always works on the tables and the option sets of concern of each side**, never on everything a database holds: a production database has thousands of tables, and a check is about some of them. They are computed each time the plan is resolved, from what was read and the scopes the parameter names ([dmt_core_scope.md](dmt_core_scope.md#of-concern)):

```text
active reading of the database (1 200 tables, 3 000 option sets)
      │  tableScope:  a table scope, the whole of it or groups of it      none: every table read
      │  choiceScope: an option set scope; or those the columns of the    none: every option set read
      ▼               tables of concern use (local, global, both)
of concern (11 tables, 9 option sets) ──▶ what an action may name · what a form offers · what is suggested
```

- **A scope a parameter names is a set of names, held against the definitions of the parameter whoever holds it**: one of its database, one of the plan's own (`{plan}.scope.{id}`: made in the plan, imported from the database, or copied in when the parameter is localized), or one of another database. The two sides have each their tables and option sets of concern; when both are one database, or call their tables the same, they name the same scope, and each keeps what it finds of it.
- An item of a scope that finds nothing in the definitions is a **warning** of the parameter, and the rest goes on; **a scope that is gone, empty, or finds nothing at all narrows nothing** (`scope-missing`, said): what is of concern narrows what a form offers and suggests, and an action names its tables itself. An action naming a table that is defined but out of concern is a warning saying which scope leaves it out.
- What is of concern is said with the parameter (`concern`: how many of how many, the scope as it is named, `Facility:{Masters,Ledgers}`), and frozen with the plan by an execution.
- **Actions are made for what is of concern**: every source table with the target table it most likely corresponds to, their columns matched ([Actions added](#actions-added)).

### Actions added

`check/plan/action/add` makes actions one of three ways:

| given | makes |
| --- | --- |
| `{ from: table-map, param, mapList }` | one per table map of a migration plan parameter: its rules and how rows are found taken from the map, by reference |
| `{ pairList: [{ source, target }], kind?, isColumnMatched?, columnExcludeList? }`, or one `{ source, target }` | one per pair of tables, each side a table of the plan or what is taken into it ([The tables of a plan](#the-tables-of-a-plan): `{ param, table }`, `{ param, copyOf: source }`, …), its rules written in it. With `isColumnMatched` (the default) **the columns of the two tables are matched** and each pair compared the way its types call for ([Rules proposed](chk_impl_action.md#rules-proposed)), but the columns left out (`columnExcludeList`; not said: the config `check.columnMatchExcludeList`). Without it no column is compared yet |
| `{ action }` | one, written whole |

The pairs come from a person, or from the suggestion pairing the tables of concern of two parameters (`suggest/table/pair`, [dmt_impl_suggest.md](dmt_impl_suggest.md#tables)).

### Reference or inline

What an action needs beyond its two tables it **takes from a parameter by reference, or defines itself** ([An action as it is written](chk_impl_action.md#an-action-as-it-is-written)): how a row is found and how the columns are judged, from a table map of a migration plan parameter or written in the action; an option set mapping, one of a migration plan parameter, one of the plan, or written in the rule.

**An option set mapping of the plan** (a line of its `choiceMapList`, in the shape every plan keeps them in: [Option set mappings](dmt_core_plan.md#option-set-mappings)) maps an option set of one database parameter to one of another. It is made by taking the two option sets from the database parameters of the plan (one parameter twice, or two), as they are defined, never from nothing; its pairs are proposed by value, then by label (`check/plan/choice/propose`). A map a column of an action names is not removed. A map is value to value: an option set it names that is not defined any more is said, and the map still works. One imported from a migration plan says where it came from (`from: { param, key, plan }`), and follows none of it.

### Resolving, problems

**Resolving a plan follows every name and compiles every action into its [spec](chk_impl_action.md#the-spec)** (`PlanResolver` of `check_plan.py`, on the shared one: [Resolving](dmt_core_plan.md#resolving)): `check/plan/get` answers the plan as written and as resolved, with the problems met and what is not found as expected (`dependList`). What cannot be resolved is a problem, never an exception: `{ level: error | warning, where, message, abnormal? }`, said with the parameter, the action and the column. **An error is what the plan says wrongly itself** (a condition of no operator, a key of no column, an action naming no parameter of the plan, a mapping of its own that is not there) and keeps the plan from running (`isRunnable`); **what is not found as expected is an abnormality** ([Dependencies](#dependencies)), a warning: what needs it is left out, the rest runs. The rest of the plan is still resolved and drawn.

### Options

| option | default | |
| --- | --- | --- |
| `batchSize` | config `check.batchSize`, 1000 | the rows of a batch ([Batches](#batches)); an action may say its own |
| `pageSize` | 500 | the rows read at once inside a batch: where a batch stops when paused |
| `maxConcurrency` | config `check.maxConcurrency`, 4 | **at most** so many batches going at once: a batch also needs [its workers](#workers), so with one connection on each side one goes at a time |
| `sampleMax` | 100 | the rows of each outcome a receipt carries |
| `retryMax` | 3 | how often a batch is tried again when it fails (a batch given back by a worker that stopped answering is not a try) |
| `workerCheckMaxSec` | 120 | the longest a worker that does not answer waits before it is asked again ([Workers](#workers)) |

## The execution

**An execution freezes its plan into a resource of its own** (`plan_freeze`, the item `{id}.frozen`, format `dmt.check-plan-frozen/3`: `FROZEN_FORMAT` of `check_plan.py`), which depends on nothing of the plan:

| | |
| --- | --- |
| `from` | **where it came from, said and never followed**: `{ plan, planName, versionId, versionNumber, versionCount, isUnsaved, timeSaved }`. The plan changed, checked out at another version or removed changes nothing of it; the graph has no edge from an execution to a plan |
| `document` | the plan as a document as it was read (with its changes not saved, when there were: `isUnsaved`), **its own tables and option sets in it**, each saying where it came from: a plan on its own |
| `view` | the plan as `check/plan/get` answered it then (`isFrozen`): what the app draws of it, read only, as a document or as its scenes |
| `paramList`, `actionList`, `option` | the parameters with what each stands for and what reaches it, every action that runs compiled into its spec |
| `leftOutList`, `dependList`, `problemList` | what was left out of the run and why (switched off, or what it needs not found as expected), and what was said |

A plan with an error is not frozen, nor one with nothing to run. **The version an execution is made from is kept as it was from then on** (its version locked, `CheckPlan.version_lock`), so what the execution says it came from stays what it came from: the plan is saved as a new version after it. Run with changes not saved, an execution says so (`isUnsaved`) and locks nothing; the app asks first whether to save them ([chk_impl_ui.md](chk_impl_ui.md#a-plan-as-a-document)). **A plan opened from a file** (External, [dmt_impl_file.md](dmt_impl_file.md)) is its file, one version: saved into the file (`check/plan/save` writes it, its back kept), refused a new version, locked by no execution; an execution of it lies in your data, its run data beside it.

```text
{id}           check-exec          { name, from, derivedFrom?, hash, note }: what it is, where its plan came
                                   from, and the execution it was derived from (#a-derived-execution)
{id}.frozen    check-plan-frozen   the plan as frozen: a resource of its own (internal)
{id}.report    check-report        its report: there once it is complete

run/{partition}/{id}/      journal.jsonl, run.lock, control.json, run.log     the engine's
                           prepare/{action}.json            its batches, as they were cut
                           key/{action}.json                for rows found by a key or an expression, the index of the target
                                                            (its keys; the values of the expression's columns, every id)
                           outcome/{action}/{batch}.jsonl   the outcome of every row of a batch
```

**It is run by the engine of the migration executions** ([dmt_impl_execution.md](dmt_impl_execution.md#the-engine)), so everything said there holds: its state is the replay of its journal, a run is a process of its own (`check/exec/run` starts it and answers), a pause ends the batches going at their next page, a killed run is seen as interrupted, and the next run goes on.

| step | tasks | does |
| --- | --- | --- |
| `connect.{param}` | one, **by every run** | every worker of a parameter an action names is asked whether it answers, and as whom: those that do not are asked again later; none answering ends the run (`failed`) |
| `prepare.{action}` | one | the batches of the action are cut, and for rows found by a key or an expression the index of the target read ([How a row finds its row](chk_impl_action.md#how-a-row-finds-its-row)): with a worker of the source (and of the target, for a key or an expression) |
| `batch.{action}` | one per batch | the rows of its range are read, filtered, looked for, judged; their outcomes written: with a worker of each side |

| state | |
| --- | --- |
| `before` | made, not run yet |
| `ongoing` | a run goes |
| `paused` | no run goes and it is not complete: paused by a person, after a crash, or because a batch failed or no worker of a database answered when the run started (`reason`) |
| `complete` | every batch done; `isClean` when every action is clean. Its report is written |

**Every batch can be done twice**: it only reads, and its outcomes are one file written whole when it ends, so a batch a killed run left half done is done again and counted once. An execution is never run again from the start: another check of the same plan is another execution.

**An execution made by an earlier version of the tool** (its item of the shape before, `{ name, note, plan: { key, name, hash }, timeCreated }`, or its plan frozen in another format than `FROZEN_FORMAT`) **is said so, never run**: `isEarlierVersion` beside `problem` in `check/exec/get` and the list, *made by an earlier version* in the side panel, and every call that would run it answers it (conflict) instead of saying its plan changed or was lost (`exec_version_problem` of `dmt/run/instance.py`, asked first by `CheckExec.frozen`). It is looked at, its state replayed from its journal; another check of its plan is a new execution. The integrity messages stay for an execution of the current shape: its plan as frozen gone (*lost the plan it froze*), or changed since (*changed since*).

### Workers

**A worker is one account working for one database parameter, one task at a time** (`dmt/run/worker.py`, nothing of a check in it). Why several at once, and when several accounts: [Requests at once](dmt_core_connection.md#requests-at-once). A batch going shows on its block the number of its first worker (its place among the workers of its parameter, as the map of workers lists them; every worker of it under the pointer). The workers of a run are made when it starts, from the frozen parameters: the connection of a parameter (or of its database), or each connection of its pool, each `workerPerConnection` times; one driver per connection, shared by its workers.

```text
batch 7 of Members ── hires ──▶ a worker of source  (Legacy, #1)     one task at a time each
                    └─ hires ──▶ a worker of target  (Cloud, #2)      released however it ends
```

- **A task starts once it has hired its workers** (the engine's admission: [dmt_impl_execution.md](dmt_impl_execution.md#admission)): a batch a worker of each side it reads, the cutting of the batches one of the source (and of the target when rows are found by key or by an expression). Until then it waits, and is shown waiting, not going. So what goes at once is what the workers carry: with one connection on each side, one batch; `maxConcurrency` is only an upper bound. An action on one database on both sides hires two of its workers when it has two that answer, else one reads both tables.
- **Health.** A worker is *not asked yet*, *answering*, or *not answering*. The connect step of every run asks each worker (WhoAmI); a worker not answering is hired by nobody and asked again after 2 s, then twice as long each time it still does not, at most `workerCheckMaxSec`, until it answers. While no worker of a parameter answers, the run waits; it neither pauses nor fails for it (only at its start, when none of a parameter answers at all, it ends `failed`, so a wrong account is said at once).
- **A worker that stops answering while it works** gives its batch back: a failure of the database through it asks it at once whether it still answers (`WorkerGuard`); it does not, so it is *not answering*, and the batch is pending again, **not checked at all** (nothing of it was written: its outcomes are one file written when it ends), not counted as a try, and done later by a worker that answers (`task-requeue` in the journal). It still answers: the failure was the batch's own, tried again up to `retryMax`, then the run pauses `failed`, as before.
- The workers, their health and what each works on are journaled (`worker-list`, `worker-health`, the workers of a task with its `task-start`) and replayed with the rest, so the page of an execution, read from another process, draws them ([chk_impl_ui.md](chk_impl_ui.md#the-page-of-an-execution)): `check/exec/get` answers `workerList`, each `{ id, param, database, connection, connectionName, user, pool?, label, state, failCount, error, timeChecked, timeNextCheck, taskDone, requeueCount, doing }`.

### Batches

**A table is cut into batches when it is about to be checked, never before**: the plan says only a size (`batchSize`). An action reading **a set of rows** cuts the set instead, a batch every `batchSize` of its ids in the order the database keeps ids, nothing read to cut them (`id_list_cut`; [Which rows are checked](chk_impl_action.md#which-rows-are-checked)); what follows holds alike. The prepare step reads the ids of the source table in their order, 5000 at a time, and closes a batch every `batchSize` rows: `{ index, lo, hi, rowCount }`, a batch the rows whose id lies in a range (`range_list_scan`, `dmt/run/id_range.py`). So batches hold as many rows whatever the ids look like, a table of ten rows is one batch, and a filter leaves the cut alone (a batch may check fewer rows than it reads). The migration plan cuts by the same module (`range_list_fixed`: a fixed number of ranges of the id space, decided without reading).

The batches are part of what an action and a plan answer: each batch with its range, its rows, its state and its counts in the receipt, and the execution page draws them as blocks.

### A derived execution

**An execution derived from another checks again the rows of some outcomes the other found**, by an execution of its own (`check/exec/derive`, `dmt/check/check_derive.py`). It is made once, by one action, and is then **an execution like any other**: it runs, pauses, reports, is written as a file and may be derived from in its turn. Nothing of it is special but what it says of itself.

| | |
| --- | --- |
| **what is gathered** | for each action, **the source rows of the outcomes chosen, across its batches**: 5 rows different in one batch and 2 in another make **a set of 7 rows**, the batches of the parent gone (the derived execution cuts its own when it runs). Only the batches done are read (`_gather`); an execution not complete gives what it found so far |
| **its plan** | **the plan the parent froze**, never the plan as it is now, **narrowed** (`frozen_narrowed`): each action kept reads its set of rows (`rowSet`, saying where it came from: `{ kind: exec, exec, execName, outcomeList, time }`), its spec, the plan as a document and the plan as drawn alike (the drawn one only read: its sets cut, `row_set_shown`); the other actions are out of it, each in `leftOutList` with why (`isDerivedOut`). Nothing is resolved again: its parameters, tables and rules are as the parent froze them, and `from` says the same plan and version |
| **a row count** | it has no rows to narrow to: kept as it is, counting its two tables again, when its counts differed |
| **the execution** | `exec_put` of `check_exec.py`, as `exec_create` makes one: in the partition of the parent, **saying where it came from** (`derivedFrom: { exec, execName, outcomeList, actionCount, rowCount, state, time }`: in its item, its frozen plan, its journal, its report's `exec`) **and following none of it**: the parent removed, or run on, changes nothing of it; the graph has no edge between them |

**Which rows and which actions are a person's choice, not a rule of the tool**: by default the rows of every outcome that is a problem (different, missing, ambiguous, not judged) and every action holding some, with a row count that differed; the rows of any outcome may be chosen (the same rows, checked again), and some actions alone. `check/exec/derive { id, outcomeList?, actionList?, name?, isPreview? }`: with `isPreview`, what would be made, action by action (how many rows each would check again, or why it has nothing: `isPossible`, `why`), nothing made. **Refused** for an execution that **holds no plan as frozen** (it lost it, or it changed since: nothing to narrow), for one **going** (its rows change while it goes: paused first, or let to end), and when nothing would be checked again (nothing found yet, no row of those outcomes). Named `{parent} (derived)` when no name is given, numbered when taken; derived from one derived already, after the first.

## The report

**The report is the receipts of every action of an execution with their counts summed, and what its runs did** (`report_build`; format `dmt.check-report/2`). It is built at any moment of the execution, whatever its state (not run yet, going, paused, failed, complete), and says that state; a plan the execution lost is said (`problem`), what its runs did still told.

```text
{ format: dmt.check-report/2, exec: { key, name, note, timeCreated }, from: { plan, planName, versionId, versionNumber, isUnsaved, hash },
  time, timeStart, timeEnd, state, reason, detail, isComplete, isClean, problem?,
  actionCount, actionCleanCount, batchCount, progress: { actionDone, actionTotal, batchDone, batchTotal },
  count: { read, filtered, filteredTarget, checked, same, different, missing, ambiguous, failed },
  option, paramList: [{ id, type, database, name, throughName, reading: { time, tableCount, … }, local, … }],
  leftOutList,                                  # what was left out of the run, and why
  runList, logList, errorList,                  # what the runs did (#what-the-runs-did)
  processLog: { text, size, isCut },            # the end of what the detached runs printed (run.log)
  actionList: [receipt],                        # chk_impl_action.md#the-receipt
  bundle?: { plan, exec } }                     # of a report written as a file: what the file holds with it
```

- **Once the execution is complete it is an item of its own under it** (`{id}.report`, kind `check-report`, the path `/check/exec/{id}/report`), written by the run that completed it. Before that the same data is built from what the runs left so far and marked live (`isLive`), kept nowhere. An item a version before wrote (`/1`: no runs, no log, no errors) is built again when it is read.
- **Written as a file at any moment** ([A report as a file](#a-report-as-a-file)): `check/exec/export`.
- **Its rows written as an Excel workbook** ([The rows as an Excel workbook](#the-rows-as-an-excel-workbook)): `check/exec/excel/export`, and of a report read from a file `check/report/excel/export`.
- It carries the first rows of each outcome (`sampleMax`); every row is beside the execution (`check/exec/outcome/list { id, action, outcome? | outcomeList?, batch?, limit, offset, isSideBySide? }`: of one outcome or of several, listed outcome by outcome, what differs first; with `countByOutcome`, how many rows of each the action or the batch holds; `isSideBySide`: those of the page that are not the same also side by side, `sideBySide`: [chk_impl_ui.md](chk_impl_ui.md#side-by-side), `dmt/check/check_sides.py`), or in a file holding the execution as it was. **One row whole** (`check/exec/row { id, action, row }`): a line keeps only what differs and the values of its key, so the row of the source and the rows of the target it was held against are read again now, through what the parameters of the plan as frozen are bound to (the first connection of each, as its runs reach it), every column of each table as the plan's tables describe it and a row answers, each pair of columns judged again by the functions a batch judges with; what the run recorded is answered beside, and whether the row judges otherwise now; a database not reached is said, the line alone shown ([A row whole](chk_impl_ui.md#a-row-whole)).

### What the runs did

**What the runs of an execution did is told from its journal, never kept** (`journal_log` of `dmt/run/run_log.py`, the teller of `dmt/check/check_log.py`; shared with the migration execution: [What the runs did](dmt_impl_execution.md#what-the-runs-did)), as its state is ([The execution](#the-execution)): `check/exec/get` answers it, so its page shows it while a run goes, and the report carries it.

| | what | from the journal |
| --- | --- | --- |
| `runList` | every run: `{ index, runId, timeStart, timeEnd, reason, host, pid, error, requestCount }`; `reason` how it ended (`completed`, `paused`, `failed`, `interrupted`: ended without saying so, found by the next run), none while it goes | `run-start`, `run-end`, `run-interrupted` |
| `logList` | **the log**: a line per thing the runs did, in their order, `{ index, time, run, level: info \| warning \| error, kind, text, …what it is about }` (`param`, `action`, `actionName`, `batch`, `worker`, `workerLabel`, `attempt`, `isFinal`, `error`, `count`, …). `text` is the English of it for whoever reads the file; the app words a line by its `kind` and values | made, a run started (where, which process), its workers, the workers of a parameter asked (how many answer, as whom), the batches of an action cut, every batch of an action done (its counts), a batch failed (tried again, or given up), a batch given back by a worker that stopped answering, a worker not answering and answering again, a pause asked, a run ended (how, its error) |
| `errorList` | **every error met**, `{ index, time, run, level, kind, where, message, trace?, …the same }`, its message whole and the trace of where it was raised (where a line of the log says its first line). `kind`: `batch`, `prepare`, `connect` (a task failing: `attempt`, `isFinal`), `requeue` (a batch given back: a warning), `worker` (a worker that stopped answering: a warning), `crash` (a run that ended without saying so: a warning), `run` (the run failing whole, not through a task), `row` (the rows of an action that could not be judged, `count`, the reason of the first; from the counts, not the journal) | `task-fail`, `step-fail`, `task-requeue`, `worker-health`, `run-interrupted`, `run-end` |

A step failing is said once, by its task; a run ending because a step failed says no error of its own. A worker asked again and again while it does not answer is said when it stops answering and when it answers again, not at every try. What a detached run printed (`run.log`: a crash says there what happened) is not in the journal: the report carries its end (`processLog`, the last 64 KB from a whole line, `isCut`).

### A report as a file

**A report is written as a file of its own at any moment of its execution, complete or not** (`check/exec/export`, `dmt/check/check_report.py`, a `ReportSpec` of `dmt/run/report_file.py`, shared with the migration execution report: [A report as a file](dmt_impl_execution.md#a-report-as-a-file)): a pack of kind `check-report` ([dmt_impl_file.md](dmt_impl_file.md#the-pack)) under a new key, its main item the report as it is then, and **as the person chooses, each on its own**:

| part | kind | holds | what it lets a reader do |
| --- | --- | --- | --- |
| (the report) | `check-report` | the report (`bundle` says what goes with it) | its figures, receipts (the first rows of each outcome), runs, log, errors |
| `.plan` (`isPlan`) | `check-report-plan` | **the plan as the execution froze it** (what `check/exec/frozen` answers: its document, its view, the spec of every action) | read the plan it ran, as a document or as its scenes, whatever became of the plan |
| `.exec` (`isExec`) | `check-report-exec` | **the execution as it was**: `{ item, view, time }`, `view` what its page drew then (`check/exec/get`); and **its run folder** as files of the zip (`run/journal.jsonl`, `run/run.log`, `run/prepare/…`, `run/outcome/…`; not the keys of the target, nor the lock) | open the execution as it was, every row of every batch |

A report holding the execution is a zip (a YAML file carries no files: refused, said); without it, one YAML file or a zip. `check/exec/export/size` says what the execution would add (its files, their size, its rows) before it is chosen.

**A report read from a file is a resource of its own, read only** (opened as External, or imported: [dmt_impl_file.md](dmt_impl_file.md)):

```text
{key}          check-report         /check/report/{key}           the report as it was written
{key}.plan     check-report-plan                                  the plan as frozen (a dialog of its page)
{key}.exec     check-report-exec    /check/report/{key}/exec      the execution as it was
run/{folder}/{key}/                                               its run folder, placed from the file
```

- **It says, and follows none of it**: which execution it is of (`exec`), where its plan came from (`from`), on which databases it ran (`paramList`). It names nothing (`needList` empty, `REFERENCE_BY_KIND` none), so a report of an example opens as External as any other, and the graph has no edge from it; what it names is a link while it is here, else its name as said.
- **Nothing of it is changed here**: Save is refused (Save As writes a copy, its run folder with it), the bar of its file says *Read only*; an imported one is removed (`check/report/remove`), one opened is closed.
- **A file a version before wrote** (a bare `dmt.check-report/1` in JSON or YAML) is read as a report (the kind's `bareFormat`), saying so (`isFormatBefore`): it has no runs, log or errors.
- Its rows are read from the run folder it carries (`check/report/outcome/list`), and refused when it was written without the execution (its receipts carry the first rows of each outcome); its plan likewise (`check/report/plan`). One row whole (`check/report/row`) is what its line holds, the file reaching no database: from the run folder it carries, else from the first rows its receipts carry, with the columns of the plan as frozen when it holds it.

### The rows as an Excel workbook

<a id="the-rows-as-an-excel-workbook"></a>**What an execution found, or a report read from a file holds, is written as an Excel workbook for people who do not have the tool** (`check/exec/excel/export`, `check/report/excel/export`; `dmt/check/check_excel_export.py`, the same from Rust: `rust-check/src/excel_export.rs` over the writer every Rust program shares, `rust-common/check/src/sides_excel.rs`, with which the Migration check execution tool writes the sheets of its own export: [chk_impl_exec_tool.md](chk_impl_exec_tool.md#exported-for-people)): the actions asked for, each a sheet, in the order asked, the rows of the outcomes asked of each, **side by side as the receipt shows them** ([chk_impl_ui.md](chk_impl_ui.md#side-by-side), `sideBySide` of `outcome/list`: nothing is judged again, nothing read from a database). A row count has no rows: it is not written.

```text
check/exec/excel/export   { id,  actionList: [{ id, outcomeList? }], language?, includeSummary?, sameCell?, path? | fileName? }
check/report/excel/export { key, actionList: [{ id, outcomeList? }], language?, includeSummary?, sameCell?, path? | fileName? }
  -> { path | exportId + fileName, sheetCount, rowCount, isCut }
check/excel/download      { exportId }        the file written for a browser ([dmt_impl_export_file.md](dmt_impl_export_file.md#the-export-file), export/check-excel/)
```

| | |
| --- | --- |
| `actionList` | one at least; an action the execution does not hold is refused |
| `outcomeList` | the outcomes of its rows, one at least of `same`, `different`, `missing`, `ambiguous`, `failed` (another is refused); none said: those that are a problem. Written in the order the rows are listed in (what differs first), whatever order they were asked in |
| `language` | `en` (when none is said) or `ja`: the words and the font of the workbook ([Excel](dmt_impl_export_file.md#excel)); the names of tables and columns as they were read |
| `sameCell` | what a cell with nothing wrong says: `value` (when none is said), what the cell holds, as the run kept it (`same` of its row: [What becomes of a row](chk_impl_action.md#what-becomes-of-a-row)); `equal`, ＝. A run made before the values were kept says ＝ in either; another word is refused. In the app a tick of the wizard: *Write the values of cells with nothing wrong* |
| `path`, `fileName` | written where `path` says (the app, after the system's dialog); else kept as an export file under `fileName` (checked as every such name) and downloaded by its `exportId` |
| a report | its rows are those its file carries: one written without the execution is refused, as its `outcome/list` is |

| sheet | what it holds |
| --- | --- |
| *Summary* (概要; unless `includeSummary` is false) | what was checked and its state; a row per sheet: its number, the check item, **the name of its sheet as a link to it**, its two tables, its counts (checked, and each outcome), the outcomes written and how many rows of them. Its heading frozen, a filter on it |
| a sheet per action, named by it (`sheet_name_safe`) | row 1 the check item and its two tables, row 2 the outcomes written; row 3 the two sides (*Source: …*, *Target: …*), each over its columns; row 4 the heads: *Outcome*, then on each side the row's own id, the columns of its key (*Finds the row* under their names) and **the columns compared in which a row written has something wrong** (a column held by the name of its record marked *Its name*; the logical name under the display name). Rows 1 to 4 frozen, a filter on row 4 |
| its rows | **a line per row of the target a source row found** (a row that found several: a line each, its own words repeated; none: *No row of the target* and the right greyed), the outcome in its color, **a cell that differs filled red** with what it became after its steps under it (`→ …`), a value a step refused or a record not there amber; where a column is the same, **its value** (or ＝: `sameCell`), in the color of a cell with nothing wrong. **A row that is the same** is kept by a run as its two ids alone ([chk_impl_action.md](chk_impl_action.md#the-receipt)): written as a line of ＝ between them, so every row checked can be listed |

Every cell is a text, never a formula. A sheet holds a million rows at most: cut there, said in its last line and by `isCut`. **A result is as large as its tables** (150 000 rows of one action and more), so python writes the workbook row by row with the streaming writer ([A workbook of very many rows](dmt_impl_export_file.md#a-workbook-of-very-many-rows)), Rust with `rust_xlsxwriter`; **the two write the same workbook cell for cell** (the values of every cell, what is merged, frozen, filtered and linked: `tests.test_rust_parity`), so a word, a rule or a cell changed in one is changed in the other. The Migration check execution tool writes a workbook of its own from an output folder ([chk_impl_exec_tool.md](chk_impl_exec_tool.md#exported-as-one-file)): another layout, of that tool alone.

## As resources

| kind (`react-doc-package/db-migration-tool/type.yaml`) | key | path |
| --- | --- | --- |
| `check-plan` | `{id}` (its versions: those of the item) | `/check/plan/{id}` |
| `check-plan-draft` (internal) | `{plan}.draft`: its changes not saved, and its place among the plans (`rank`) | |
| `scope` | `{plan}.scope.{id}` | `/check/plan/{id}/scope/{scope}` |
| a table of a plan (in its document) | `tableList[].id` | `/check/plan/{id}/table/{table}`; its list `/check/plan/{id}/table` |
| `check-exec` | `{id}` | `/check/exec/{id}` |
| `check-plan-frozen` (internal) | `{exec}.frozen` | |
| `check-report` | `{exec}.report` | `/check/exec/{id}/report` |
| `check-report` read from a file | `{key}` | `/check/report/{key}`; the list `/check/report` |
| `check-report-plan` (internal), `check-report-exec` | `{key}.plan`, `{key}.exec` | the execution as it was: `/check/report/{key}/exec` |
| the plugins it holds, Query and Table comparison ([dmt_core_plugin.md](dmt_core_plugin.md#a-host), `dmt/check/check_plugin.py`) | a folder each, `plugin/check/{plugin}/` | `/check/plugin/{plugin}`, beside the plugins of the framework under `/check/plugin` |

An execution and what is under it lie in the partition of its plan, a plan made from an example migration plan in `example`; an execution derived from another, in the partition of that one. A plan and an execution are renamed by their path (`dmt/core/resource_rename.py`). **The plans stand in the order a person drags them into** on the page *Migration check plans* (its icons or its rows), those of each data folder among themselves: the rank of each, kept in its draft beside its versions (`check/plan/move`; [The order of a list](dmt_core.md#the-order-of-a-list)). The executions stand by when they were made, and the actions of a plan in the order they run: neither is dragged.

**The graph of the tool** (`check/graph`, `check_graph`) is a graph of its own in the form of `project/graph`, under the root `/check`: the node of the tool, **the base resources** (the API systems, the connections and pools, the databases with their canvases: `base_graph(project, root)` of `dmt/core/graph.py`, the same nodes and paths the migration's graph holds), the plans and the executions with their reports, and the reports read from files (`/check/report`, each with the execution as it was under it when its file holds it). A plan holds its scopes as a database holds its own, and its tables under one node of them (kind `check-table`, `/check/plan/{id}/table`), renamed by their path. Edges: a plan to each database parameter (named by the parameter), to what it is reached through, to a migration plan it takes rules from. **An execution has no edge to its plan**: it froze it into a resource of its own; nor has a derived execution one to the execution it was derived from (its node says it: `derivedFrom`, and its text begins *derived ·*); a report read from a file has no edge at all. So the tool stands alone in an executable holding nothing else: a database is made, reached and read there.

## The apis

| | |
| --- | --- |
| the operators | `etl/op/list`, `etl/step/apply { stepList, value, row? }` |
| plans | `check/plan/list` (in their order), `/get { id, version? }`, `/create { name?, paramList?, migPlan? }`, `/update { id, patch }` (name, description, note, option, the order of the actions), `/move { id, before?, after? }` (its place among the plans, kept beside its versions), `/remove` |
| a plan made of other plans | `check/plan/compose/source` (every plan with its actions in short), `check/plan/compose { actionList: [{ plan, action, name? }], name?, description?, bindingList?, isPreview? }` ([A plan made of other plans](#a-plan-made-of-other-plans)) |
| a folder for the execution tool | `check/run-folder/preview`, `/write`, `/download` ([chk_impl_run_folder.md](chk_impl_run_folder.md#the-apis)) |
| versions | `check/plan/save { id, isNewVersion?, note? }`, `/discard`, `/version/list`, `/version/checkout { id, version, isDiscarded? }`, `/version/alias/set { id, version, alias }`, `/version/remove { id, version }`, `/version/compare { id, before?, after?, context? }` ([A document in versions](#a-document-in-versions)) |
| dependencies | `check/plan/localize { id, param, choiceList?, isScopeTaken? }`, `/depend/rebind { id, table, to?, version?, column?, side? }`, `/depend/accept { id, action?, table? }`, `/depend/drop { id, table, column, side? }` ([Dependencies](#dependencies)) |
| its tables | `check/plan/table/list { id }` (the plan's tables: where each is assumed to be, its versions, what reads it, what it is against its database as read), `/table/get { id, table, version? }`, `/table/add { id, param, copyFrom?, logical?, name?, note? }`, `/table/set { id, table, patch }`, `/table/column/set { id, table, data, column? }`, `/table/column/remove`, `/table/version/add { id, table, note?, isRead?, isMoved? }`, `/table/use { id, table, version, actionList?, side? }`, `/table/remove`; `check/plan/choice/copy { id, param, choiceList }` ([The tables of a plan](#the-tables-of-a-plan)) |
| parameters | `check/plan/param/set { id, param }` (added, or bound anew, with its scopes), `/param/remove { id, param }`, `check/plan/table/list { id, param }` (what is offered of it: the tables and option sets of concern, the plan's own there over its database as read, each table saying whether it is the plan's, whether it is in the database as read, whether an action reads it already), `check/plan/table/get { id, param, table }` (one table by its logical name among the definitions, of concern or not: the table a lookup refers to), `check/plan/table-map/list { id, param }` (of a migration plan parameter) |
| scopes, suggestions | `scope/*` with the plan as holder ([dmt_core_scope.md](dmt_core_scope.md#the-apis)); `suggest/*` with `{ plan, param }` as a set of tables ([dmt_impl_suggest.md](dmt_impl_suggest.md#the-apis)) |
| actions | `check/plan/action/add { id, add }` ([Actions added](#actions-added)), `/action/get`, `/action/set { id, action, data }`, `/action/inline`, `/action/remove`, `/action/run { id, action, rowMax? }`; `check/action/kind/list`; `check/action/run { spec, rowMax? }` |
| option set mappings | `check/plan/choice/get { id, param, choice }`, `/choice/propose`, `/choice/set`, `/choice/import { param, key, name }` (a mapping of a migration plan parameter copied into the plan under a name of its own, an alias; it keeps `from: { param, key }`), `/choice/remove` |
| executions | `check/exec/list`, `/get` (with `runList`, `logList`, `errorList`), `/create { plan, name? }`, `/derive { id, outcomeList?, actionList?, name?, isPreview? }` ([A derived execution](#a-derived-execution)), `/update`, `/run { id, isDetached? }`, `/pause`, `/frozen` (the plan as frozen, with its `view` and `document`), `/receipt { id, action }`, `/outcome/list`, **`/row { id, action, row }`** (one row whole, read again now through what the execution is bound to: [A row whole](chk_impl_ui.md#a-row-whole), `dmt/check/check_row.py`), `/report`, `/remove` |
| a report as a file | `check/exec/export { id, isPlan?, isExec?, container?, path?, fileName? }` (to `path`, else into `export/resource/` for `file/download`), `check/exec/export/size { id }`; read again: `check/report/list`, `/get { key }`, `/plan`, `/exec`, `/receipt { key, action }`, `/outcome/list { key, action, outcome?, batch?, isSideBySide? }` (side by side, of the action as its receipt says it), `/row { key, action, row }` (one row whole as the file holds it: a report reaches no database), `/remove` ([A report as a file](#a-report-as-a-file)) |
| the rows as an Excel workbook | `check/exec/excel/export { id, actionList, language?, includeSummary?, path?, fileName? }`, `check/report/excel/export { key, … }`, `check/excel/download { exportId }` ([The rows as an Excel workbook](#the-rows-as-an-excel-workbook)) |
| a pack of the input tool | `check/input/inspect { path \| content + name }`, `check/input/import { …, mode: plan \| into, into?, pickList?, paramBySide? }` ([chk_impl_input.md](chk_impl_input.md#read-by-the-migration-check)) |
| the graph | `check/graph` |

Every answer is `{ code, message, data }` ([Answers](dmt_impl_api.md#answers)). From the command line ([dmt_impl_cli.md](dmt_impl_cli.md)):

```sh
dmt check-plan create --mig-plan <plan id> --name "Legacy against Cloud"  # its databases and itself as parameters, an action per table map
dmt check-plan add <plan id> source.new_area target.new_area               # one more action, its rules proposed from the names
dmt check-plan try <plan id> <action id> --rows 50                         # that action now, nothing kept: its receipt
dmt check-plan save <plan id> --new --note "users by sign-in name"          # the changes as a new version (without --new: into the version read)
dmt check-plan versions <plan id>                                          # its versions, the latest first
dmt check-plan checkout <plan id> v1 --discard                             # another version read and changed from then on
dmt check-plan tables <plan id>                                            # its tables: where each is assumed to be, versions, what reads it, against its database
dmt check-plan table-copy <plan id> source.new_unit --into target          # a table copied into the plan, assumed to be in another database
dmt check-plan table-version <plan id> <table id> --read --move            # copied again from its database as read, its actions moved to it
dmt check-plan localize <plan id> source                                   # what it still takes from there (option sets, scopes) copied into it
dmt check-exec create <plan id>
dmt check-exec run <execution id>                                          # ctrl-c pauses; run again goes on
dmt check-exec derive <execution id> --outcome different,missing --preview  # what would be checked again, action by action
dmt check-exec derive <execution id>                                       # those rows checked again: a new execution, its plan narrowed
dmt check-exec report <execution id>
dmt check-exec outcome <execution id> <action id> --outcome different
dmt check-exec export <execution id> --plan --exec --out report.zip    # at any moment; --plan, --exec each as wanted
dmt file open report.zip                                                 # a report read again (or: dmt file import)
dmt check-report show <report key> --log                                 # its state, receipts, runs, errors, the log
```

## Tests

`backend/tests/test_check_depend.py`: a plan saved into its version and as a new one, nothing to save said, changes thrown away, another version checked out (refused with changes not saved), a version read alone never written; an execution freezing its plan into a resource of its own (where it came from, the view and the document with its own tables), the version it was made from kept as it was, the plan removed and the execution run still; an execution of changes not saved saying so and locking nothing; **the tables of a plan**: an action made copying its tables in once; a table not in its database yet checked by a copy assumed to be there (said `table-not-read`, the plan runnable), renamed for it and its change accepted; a version keeping what its actions read, a column taken out of a new one, the actions moved to it and the column said missing, put back, changed and accepted, copied again from its database; an action moved to another table holding what it expects against it; a table not of the plan leaving its action out, pointed at one, a version it lacks; bound to nothing, the actions reading their own tables and not running; a plan of the format before its tables read as one holding them; a plan in a file holding its tables, saved into it, refused a new version, run; a column gone leaving its rules out, pointed at another column, its rules dropped, a column of a key not dropped from there; what a migration plan gives localized into the actions; a scope gone narrowing nothing. `backend/tests/test_worker.py`: a task given a worker of each type it names or nothing, two of one type when two answer, an unhealthy worker hired by nobody and asked again later, waiting longer each time up to the max; with one connection on each side one batch at a time, more with more workers (a pool, `workerPerConnection`), `maxConcurrency` still the bound; one database on both sides; a worker that stops answering gives its batch back, not counted as a try, every row checked once; a failure of the batch itself tried again as before; a run waiting while no worker of a side answers; a side none of whose workers answer ending the run at its start. `backend/tests/test_scope.py`: what is of concern of a plan through scopes and their groups, actions added for the pairs suggested with their columns matched, the columns left out. `backend/tests/test_check.py`: a plan made from a migration plan takes its rules from the table maps; what the plan says wrongly is an error and what is not found is tolerated (a rule or an action left out, the rest run, and frozen so); a column no row answers never read (proposed as not compared, a rule comparing it compiled as not compared with a warning, a key or a pair of columns of the records referred to needing it an error, learnt from the database read again without the plan's tables taken again); the active reading follows the head a person chose; the example before and after its migration (what is missing before is the same after, but the row changed on purpose); batches cut when the table is about to be checked, of exact sizes; a run that failed goes on without a batch done twice; the report as an item under its execution (its runs, its log) and as a file; a filter of the source, and one of the target leaving out the rows it does not keep while a missing row stays missing; a set of rows read by their ids in batches of the set, its conditions still keeping some, a row the source has no more not judged, a trial reading its first ids, what a set may be (ids of rows, one at least, of a row comparison); **an execution derived from another**: the rows of the outcomes of concern gathered across its batches into a set per action, the plan it froze narrowed (its specs, document and view), a row count counted again, run to its report saying where it came from, the parent removed and the derived one derived from in its turn; the rows and the actions chosen (the same rows too, actions left out said why, what has nothing to check again refused); one that checked nothing yet, or holds no plan as frozen, not derived from; rows found by a key (missing, ambiguous, an empty key); **rows found by an expression** (the code and the name telling apart two rows of a code, the code or the name finding both, the code and not the name finding the other, a row of no value not judged, tried on its first rows, a column it names not there leaving the action out); every way a column is judged the same, a lookup by the records it refers to included (a pair of columns, AND, OR, NOT, a record not where its lookup says); an action run as a function; the name of what a lookup refers to read through the mock Web API; a column not valid for read kept so by the scan, and a `$select` naming it refused as Dataverse does; what the tool writes against the kinds its package declares. The example makes a plan and runs it ([dmt_impl_example.md](dmt_impl_example.md)). `backend/tests/test_check_identify.py`: how a row finds its row by an expression, with no database: written and compiled keeping its tree (a column not there leaving it out, no pair an error, a not of several an error when compiled too), what an action names by it and a column renamed in it, the input format keeping it half written; the index of the target (each column read once, rows with no value), AND, OR and NOT as sets, one row, missing, ambiguous, a pair of an empty value holding of nothing, every value empty or a step refusing one not judged. `backend/tests/test_check_row.py`: **one row whole** (`dmt/check/check_row.py`): a row found by its id read again and judged now (every column, how it is found first, the pair that differs), changed in the target since and said so, gone from it since; rows found by a key (an ambiguous row's rows judged as when it was checked, a key empty said on the row of the source, a missing one not looked for again); a database that cannot be reached (the line and why), a database refusing so wide a read (the columns the action reads, said); a column no row answers never read; a report as its file holds it (with its plan, without); the pure part as `rust-common/check` row.rs tests it. The Rust backend answers the same: `tests.test_rust_parity` (`TestCheckExecution`: a row of each outcome of each action, then a row changed in both copies of the databases; `TestCheckReport`).

`backend/tests/test_check_excel_export.py`: **the rows as an Excel workbook**, read back as Excel reads it (an execution written a sheet per action in the order asked, after a summary linking to each; a row that differs with its two values, never a formula; a row that found two on two lines; a row not looked for with no row at the right; the rows that are the same as lines of ＝; in Japanese, without a summary, downloaded; a report file carrying its rows written the same, one without them refused; no action, an unknown action, no outcome, an unknown outcome, another language and a name no file takes refused; no outcome said: those that are a problem). `tests.test_rust_parity` holds the workbook Rust writes to it, cell for cell.

`backend/tests/test_check_report.py`: **what the runs did** (a report before any run; a failed run saying its batch errors, tried again then given up, with their trace, and its log, the page of the execution saying the same; a run that ended without saying so; workers stopping and answering again, a batch given back; a plan lost, what the runs did still told and the report written without it); **a report as a file** (written with the plan and the execution as a zip, refused as one YAML file, its run folder carried but its keys and lock; opened as External under the reports, relating to nothing, its plan and its execution as they were, every row read from the run folder it carries; read only, Save As carrying the run folder, closed taking it away; written alone, imported, its receipts' first rows, removed; of an example, opened as External all the same; a file of the format before; a zip naming a file outside its folder refused).
