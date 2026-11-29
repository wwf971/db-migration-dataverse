<!-- Data check (chk): whether the rows of a source table are in a target table, and the same. Check actions as functions, the check plan (one document kept in versions: a series of actions on the parameters it depends on by name, the tables and option sets of concern of each through scopes, actions added for pairs of tables; what is not found as expected tolerated, processed, localized), the check execution (a plan frozen into a resource of its own and run in batches, each by the workers it hires), the check report, the tool of the app. The root of the documents chk_impl_{part}.md. Parent document: dmt_impl.md -->

# Data check: Design

**Data check** (検証; `check` in ids, paths and apis, `chk` in the names of its documents) answers one question about two tables: **is every row of the source in the target, and the same?** It is a tool of its own beside the migration ([The tools](dmt_impl_ui.md#the-tools)) and an executable of its own, `DataCheck` ([Build targets](dmt_impl_build.md#build-targets)): it only reads the two databases, and what it finds is data a person exports and shows.

```text
database (source) ┄┐  parameters: what the plan depends on, by name and type, each bound to an
database (target) ┄┤  instance (a database with what it is reached through; optionally migration
mig-schema ┄┄┄┄┄┄┄┄┤  schemas to take rules from), rebound at any time; what it takes localized
                   ▼
check-plan ──── one document in versions: actions, each about one source table and one target
     ┆            table (which rows · how a row finds its row · how each column is judged the
     ┆            same), each saying what it expects of its tables
     ┆  frozen into a resource of its own (says which version it came from, follows none of it)
     ▼
check-exec ──── the plan as it was, run in batches of ranges of ids; per row an outcome
     │  complete
     ▼
check-report ── the receipt of every action: counts, batches, the columns that differ, the first rows
```

| concept | what it is | where |
| --- | --- | --- |
| **check action** | one check of one pair of tables, **a function of its parameters** answering a **receipt** | [chk_impl_action.md](chk_impl_action.md) |
| **check plan** | a series of actions, each fully said, on the parameters it depends on by name; **one document kept in versions** | [below](#the-check-plan) |
| **check execution** | a plan **frozen into a resource of its own** and run; survives a pause and a killed process | [below](#the-execution) |
| **check report** | what an execution found: the receipt of every action, an item under the execution once it is complete | [below](#the-report) |

**It is independent of the migration and built on its model.** A check plan needs no migration schema: two databases with a reading of their tables are enough, and its rules are its own. Given a schema, an action takes its rules from a table map by reference, so *what the migration writes* and *what the check expects* are said once. It is also not the check a migration execution does on its own records ([dmt_core_mig_exec.md](dmt_core_mig_exec.md#a-record): created, the same, a conflict): that one judges what a run wrote, as it writes; this one reads both sides afterwards, whoever wrote them.

| part | where | document |
| --- | --- | --- |
| the ETL operators: pipelines, values compared, row filters | `dmt/etl/` | [dmt_impl_etl_ops.md](dmt_impl_etl_ops.md) |
| the actions and their rules | `dmt/check/check_action.py`, `check_rule.py` | [chk_impl_action.md](chk_impl_action.md) |
| the plan: its document, its versions, resolving it | `dmt/check/check_plan.py` | [below](#the-check-plan) |
| what it depends on: expectations, abnormalities, names pointed elsewhere | `dmt/check/check_depend.py` | [below](#dependencies) |
| the execution and the report | `dmt/check/check_exec.py` | [below](#the-execution) |
| batches by ranges of ids | `dmt/run/id_range.py` | [below](#batches) |
| the graph | `dmt/check/check_graph.py` | [below](#as-resources) |
| the apis, the command line | `dmt/api/api_check.py`, `dmt/cli.py` | [below](#the-apis) |
| the tool | `app/frontend/src/view/Check*.jsx`, `check-data.js`, `graph/check-plan-scenes.js`, `graph/check-plan-scene-edit.js` | [chk_impl_ui.md](chk_impl_ui.md) |

## The check plan

**A plan is one document: its parameters, the definitions localized into it, its actions, its option set mappings and its options.** One item of the workspace object (kind `check-plan`, JSON: a plan of hundreds of actions is written on every change), with its changes not saved beside it ([A document in versions](#a-document-in-versions); [As resources](#as-resources)):

```yaml
# {id}: kind check-plan, format dmt.check-plan/2
name: Legacy against Cloud
paramList:                       # what it depends on, by name and type: bound to an instance (or to none: null)
  - { id: source, type: database, database: ho93…, connection: ho93…,    # or pool: …; neither: the connection the database is bound to
      workerPerConnection: 2,                                             # optional: each connection works so many times at once (its workers)
      tableScope: { holder: ho93…, scope: ho9a…, groupList: [ho9b…] },   # optional: which of its tables are of concern
      choiceScope: { from: tables, kind: both } }                         # optional: which of its option sets
  - { id: target, type: database, database: ho94… }
  - { id: schema, type: mig-schema, schema: ho95… }                       # optional
local:                           # definitions localized: read from the plan itself, no longer from the database
  source: { tableList: [{ logical, name, columnList, …, localFrom: { database, databaseName, item, versionId, timeRead, time } }], choiceList: [] }
option: { batchSize: 1000, pageSize: 500, maxConcurrency: 4, sampleMax: 100, retryMax: 3, workerCheckMaxSec: 120 }
actionList:                      # in the order they run (chk_impl_action.md#an-action-as-it-is-written)
  - { id: a1, kind: row-compare, source: { param: source, table: new_memberbasic }, target: { param: target, table: new_member }, …,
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
| the versions | `check/plan/version/list { id }` | each numbered by its place (1, 2, …), when it was saved, its note, whether it is read now, whether it is kept as it was |
| **Check out** | `check/plan/version/checkout { id, version, isDiscarded? }` | another version made the head: read and changed from then on (its id, or `v{number}`); refused with changes not saved, unless they are thrown away |
| a version read | `check/plan/get { id, version }` | that version alone, as it was saved, resolved now: read, never written |

A plan made is its first version (`check/plan/create`); the example saves what it changed as its second. **The scopes of a plan** (`{id}.scope.{scope}`) are kept beside its versions, not in them: a version names a scope by its id, and holds it against what it is given each time. A version is never removed (its number is its place among them).

### Dependencies

**Everything a plan takes from outside is named, and held against what is found each time the plan is resolved, never followed by identity alone** (`dmt/check/check_depend.py`; the principle: [dmt_core_principle.md](dmt_core_principle.md#the-model), *Depend by name*):

| what | named by | what is expected of it |
| --- | --- | --- |
| a parameter | its id in the plan (`source`), its type | bound to an instance of its type, **changed to another of the same type at any time** (`check/plan/param/set`), or to none |
| a table | its logical name, of a database parameter (`source.new_memberbasic`) | its display name (`expect.{side}.table`) |
| a column | its logical name, in a rule, a key, a condition of an action | its display name, its type, its option set, the tables a lookup refers to (`expect.{side}.column.{logical}`) |
| an option set | its name | — |
| a table map, an option set mapping of a schema | the source table of the map, the key of the mapping, of a schema parameter | — |

- **The definitions of a database parameter** are what is localized into the plan (`local.{param}`), over the active reading of the database it is bound to (`definition_merge`: a local table or option set wins over one of the same name read); a plan bound to no database works on what is local alone.
- **What an action expects is written by the plan** whenever the action is written (`expect_update`): a column named anew is expected as its table has it then; a column named before keeps what was expected of it, so a change is said until a person accepts it; a column no longer named is dropped. Nobody writes it by hand.
- **What is not found as expected is an abnormality** (`abnormal`, `{ kind, effect, message, param, side, table, column, expected, found?, changeList? }`), said as a warning of the plan, never an error:

  | kind | effect: what is left out |
  | --- | --- |
  | `binding-none`, `binding-missing`, `through-missing` (a parameter bound to nothing, to what is gone, reached through nothing) | `run`: its actions resolve still (against what is local), and are not run |
  | `definition-none` (nothing read, nothing local), `table-missing`, `table-map-missing` | `action`: the action is left out |
  | `column-missing` | `rule`: the rule is left out, the others compared; of a key or of a condition of the rows checked, `action` |
  | `choice-missing` (the labels of an option set compared by label), `choice-map-missing` (a mapping of a schema) | `rule` |
  | `column-changed` (another type, option set, tables referred to) | `none`: compared still, said |
  | `scope-missing` (a scope gone, or keeping nothing) | `none`: it narrows nothing |

  `check/plan/get` answers them as `dependList`, each thing once with the actions meeting it (`abnormality_group_list`), each action its own (`isLeftOut`, `leftOutWhy`, `resolved.leftOutList`). **A plan runs with what is not left out** (`isRunnable`: no error, and an action that runs); what was left out is frozen with the execution and said by it.
- **A person processes them**:

  | | api |
  | --- | --- |
  | another instance bound to the parameter | `check/plan/param/set` (the parameter keeps its type; its scopes are kept, a scope being a set of names) |
  | the actions pointed at another table, or at another column of a table, wherever they name it (rules, key, conditions) | `check/plan/depend/rebind { id, param, table, to, column?, side? }` |
  | what is found taken as expected (of an action, of the actions on a table, of all) | `check/plan/depend/accept { id, action?, param?, table? }` |
  | the rules of a column that is gone dropped (not of a key, not of a condition: those change in their own form) | `check/plan/depend/drop { id, param, table, column, side? }` |
  | **localized**: what the plan takes from a parameter copied into it, **no action changing** | `check/plan/localize { id, param, tableList?, choiceList?, isScopeTaken? }`: of a database, its tables and option sets (those named; none named: every one the plan uses, and the tables its lookups refer to) copied from the active reading, each saying where from (`localFrom`), and the scopes of the database it is narrowed by copied into the plan; of a migration schema, the rules and the way rows are found taken from its table maps written into the actions, and its option set mappings a rule goes through copied into the plan (the schema used by nothing then). `check/plan/delocalize` takes definitions from the database again |

### Parameters

**A plan depends on its parameters, and its actions name them by their ids**, never by the id of a database: the same plan pointed at another pair of databases is a change of two bindings ([Dependencies](#dependencies)).

| parameter | what it gives |
| --- | --- |
| `database` | a database instance: the tables and option sets an action may name ([those of concern](#of-concern)), and **what it is reached through when the plan runs**: a connection, or a pool (its accounts worked side by side); none said: the connection the database is bound to. That is its [workers](#workers): each connection once at a time, or `workerPerConnection` times (1 to 16; not said: once, or as its pool says) |
| `mig-schema` | a migration schema: its table maps (how rows are matched, how every column is processed) and its option set mappings, for the actions to take by reference |

- **The tables and option sets of a database parameter are its definitions**: those localized into the plan, over its active reading, every table as it was read last (the head of each canvas, joined) and the option sets as scanned last (`DatabaseObject.reading_active()`, [The active reading](dmt_core_database.md#the-active-reading)), narrowed to what is [of concern](#of-concern) for what a form offers. A plan reads nothing itself; to check against the database as it is now, it is read again on its page. A table an action names that is not among them is an abnormality, the action left out ([Dependencies](#dependencies)).
- A plan made **from a migration schema** (`check/plan/create { schema }`) gets its two databases and the schema as parameters `source`, `target`, `schema`, and an action per table map, each taking its rules by reference.
- A parameter something of the plan uses is not removed; one bound to nothing is kept, and said.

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
| `{ from: table-map, param, tableList }` | one per table map of a migration schema parameter: its rules and how rows are found taken from the map, by reference |
| `{ pairList: [{ source, target }], kind?, isColumnMatched?, columnExcludeList? }`, or one `{ source, target }` | one per pair of tables, its rules written in it. With `isColumnMatched` (the default) **the columns of the two tables are matched** and each pair compared the way its types call for ([Rules proposed](chk_impl_action.md#rules-proposed)), but the columns left out (`columnExcludeList`; not said: the config `check.columnMatchExcludeList`). Without it no column is compared yet |
| `{ action }` | one, written whole |

The pairs come from a person, or from the suggestion pairing the tables of concern of two parameters (`suggest/table/pair`, [dmt_impl_suggest.md](dmt_impl_suggest.md#tables)).

### Reference or inline

What an action needs beyond its two tables it **takes from a parameter by reference, or defines itself** ([An action as it is written](chk_impl_action.md#an-action-as-it-is-written)): how a row is found and how the columns are judged, from a table map of a schema parameter or written in the action; an option set mapping, one of a schema parameter, one of the plan, or written in the rule.

**An option set mapping of the plan** (a line of its `choiceMapList`, in the shape a migration schema keeps its maps in) maps an option set of one database parameter to one of another. It is made by taking the two option sets from the database parameters of the plan (one parameter twice, or two), as they are defined, never from nothing; its pairs are proposed by value, then by label (`check/plan/choice/propose`). A map a column of an action names is not removed. A map is value to value: an option set it names that is not defined any more is said, and the map still works. One imported from a schema says where it came from (`from: { param, key, schema }`), and follows none of it.

### Resolving, problems

**Resolving a plan follows every name and compiles every action into its [spec](chk_impl_action.md#the-spec)** (`PlanResolver`): `check/plan/get` answers the plan as written and as resolved, with the problems met and what is not found as expected (`dependList`). What cannot be resolved is a problem, never an exception: `{ level: error | warning, where, message, abnormal? }`, said with the parameter, the action and the column. **An error is what the plan says wrongly itself** (a condition of no operator, a key of no column, an action naming no parameter of the plan, a mapping of its own that is not there) and keeps the plan from running (`isRunnable`); **what is not found as expected is an abnormality** ([Dependencies](#dependencies)), a warning: what needs it is left out, the rest runs. The rest of the plan is still resolved and drawn.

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

**An execution freezes its plan into a resource of its own** (`plan_freeze`, the item `{id}.frozen`, format `dmt.check-plan-frozen/2`), which depends on nothing of the plan:

| | |
| --- | --- |
| `from` | **where it came from, said and never followed**: `{ plan, planName, versionId, versionNumber, versionCount, isUnsaved, timeSaved }`. The plan changed, checked out at another version or removed changes nothing of it; the graph has no edge from an execution to a plan |
| `document` | the plan as a document as it was read (with its changes not saved, when there were: `isUnsaved`), **every definition it used localized into it** (the tables its actions name and their lookups refer to, the option sets their columns use, each saying where it came from): a plan on its own |
| `view` | the plan as `check/plan/get` answered it then (`isFrozen`): what the app draws of it, read only, as a document or as its scenes |
| `paramList`, `actionList`, `option` | the parameters with what each stands for and what reaches it, every action that runs compiled into its spec |
| `leftOutList`, `dependList`, `problemList` | what was left out of the run and why (switched off, or what it needs not found as expected), and what was said |

A plan with an error is not frozen, nor one with nothing to run. **The version an execution is made from is kept as it was from then on** (its version locked, `CheckPlan.version_lock`), so what the execution says it came from stays what it came from: the plan is saved as a new version after it. Run with changes not saved, an execution says so (`isUnsaved`) and locks nothing; the app asks first whether to save them ([chk_impl_ui.md](chk_impl_ui.md#a-plan-as-a-document)).

```text
{id}           check-exec          { name, from, hash, note }: what it is, and where its plan came from
{id}.frozen    check-plan-frozen   the plan as frozen: a resource of its own (internal)
{id}.report    check-report        its report: there once it is complete

run/{partition}/{id}/      journal.jsonl, run.lock, control.json, run.log     the engine's
                           prepare/{action}.json            its batches, as they were cut
                           key/{action}.json                for rows found by a key, the keys of the target
                           outcome/{action}/{batch}.jsonl   the outcome of every row of a batch
```

**It is run by the engine of the migration executions** ([dmt_impl_execution.md](dmt_impl_execution.md#the-engine)), so everything said there holds: its state is the replay of its journal, a run is a process of its own (`check/exec/run` starts it and answers), a pause ends the batches going at their next page, a killed run is seen as interrupted, and the next run goes on.

| step | tasks | does |
| --- | --- | --- |
| `connect.{param}` | one, **by every run** | every worker of a parameter an action names is asked whether it answers, and as whom: those that do not are asked again later; none answering ends the run (`failed`) |
| `prepare.{action}` | one | the batches of the action are cut, and for rows found by a key the keys of the target read: with a worker of the source (and of the target, for a key) |
| `batch.{action}` | one per batch | the rows of its range are read, filtered, looked for, judged; their outcomes written: with a worker of each side |

| state | |
| --- | --- |
| `before` | made, not run yet |
| `ongoing` | a run goes |
| `paused` | no run goes and it is not complete: paused by a person, after a crash, or because a batch failed or no worker of a database answered when the run started (`reason`) |
| `complete` | every batch done; `isClean` when every action is clean. Its report is written |

**Every batch can be done twice**: it only reads, and its outcomes are one file written whole when it ends, so a batch a killed run left half done is done again and counted once. An execution is never run again from the start: another check of the same plan is another execution.

### Workers

**A worker is one account working for one database parameter, one task at a time** (`dmt/run/worker.py`, nothing of a check in it). The workers of a run are made when it starts, from the frozen parameters: the connection of a parameter (or of its database), or each connection of its pool, each `workerPerConnection` times; one driver per connection, shared by its workers.

```text
batch 7 of Members ── hires ──▶ a worker of source  (Legacy, #1)     one task at a time each
                    └─ hires ──▶ a worker of target  (Cloud, #2)      released however it ends
```

- **A task starts once it has hired its workers** (the engine's admission: [dmt_impl_execution.md](dmt_impl_execution.md#admission)): a batch a worker of each side it reads, the cutting of the batches one of the source (and of the target when rows are found by key). Until then it waits, and is shown waiting, not going. So what goes at once is what the workers carry: with one connection on each side, one batch; `maxConcurrency` is only an upper bound. An action on one database on both sides hires two of its workers when it has two that answer, else one reads both tables.
- **Health.** A worker is *not asked yet*, *answering*, or *not answering*. The connect step of every run asks each worker (WhoAmI); a worker not answering is hired by nobody and asked again after 2 s, then twice as long each time it still does not, at most `workerCheckMaxSec`, until it answers. While no worker of a parameter answers, the run waits; it neither pauses nor fails for it (only at its start, when none of a parameter answers at all, it ends `failed`, so a wrong account is said at once).
- **A worker that stops answering while it works** gives its batch back: a failure of the database through it asks it at once whether it still answers (`WorkerGuard`); it does not, so it is *not answering*, and the batch is pending again, **not checked at all** (nothing of it was written: its outcomes are one file written when it ends), not counted as a try, and done later by a worker that answers (`task-requeue` in the journal). It still answers: the failure was the batch's own, tried again up to `retryMax`, then the run pauses `failed`, as before.
- The workers, their health and what each works on are journaled (`worker-list`, `worker-health`, the workers of a task with its `task-start`) and replayed with the rest, so the page of an execution, read from another process, draws them ([chk_impl_ui.md](chk_impl_ui.md#the-page-of-an-execution)): `check/exec/get` answers `workerList`, each `{ id, param, database, connection, connectionName, user, pool?, label, state, failCount, error, timeChecked, timeNextCheck, taskDone, requeueCount, doing }`.

### Batches

**A table is cut into batches when it is about to be checked, never before**: the plan says only a size (`batchSize`). The prepare step reads the ids of the source table in their order, 5000 at a time, and closes a batch every `batchSize` rows: `{ index, lo, hi, rowCount }`, a batch the rows whose id lies in a range (`range_list_scan`, `dmt/run/id_range.py`). So batches hold as many rows whatever the ids look like, a table of ten rows is one batch, and a filter leaves the cut alone (a batch may check fewer rows than it reads). The migration plan cuts by the same module (`range_list_fixed`: a fixed number of ranges of the id space, decided without reading).

The batches are part of what an action and a plan answer: each batch with its range, its rows, its state and its counts in the receipt, and the execution page draws them as blocks.

## The report

**The report is the receipts of every action of an execution, with their counts summed** (`report_build`; format `dmt.check-report/1`):

```text
{ format, exec: { key, name }, from: { plan, planName, versionId, versionNumber, isUnsaved, hash },
  time, timeStart, timeEnd, state, isComplete, isClean,
  actionCount, actionCleanCount, batchCount,
  count: { read, filtered, filteredTarget, checked, same, different, missing, ambiguous, failed },
  option, paramList: [{ id, type, database, name, throughName, reading: { time, tableCount, … }, local, … }],
  leftOutList,                                  # what was left out of the run, and why
  actionList: [receipt] }                       # chk_impl_action.md#the-receipt
```

- **Once the execution is complete it is an item of its own under it** (`{id}.report`, kind `check-report`, the path `/check/exec/{id}/report`), written by the run that completed it. Before that the same data is built from what the runs left so far and marked live (`isLive`), kept nowhere.
- **Exported as JSON or YAML** (`check/exec/export { id, format }`): a file under `export/check-report/` of the workspace, and its text in the answer for the app to save.
- It carries the first rows of each outcome (`sampleMax`); every row is beside the execution (`check/exec/outcome/list { id, action, outcome?, batch?, limit, offset }`).

## As resources

| kind (`react-doc-package/db-migration-tool/type.yaml`) | key | path |
| --- | --- | --- |
| `check-plan` | `{id}` (its versions: those of the item) | `/check/plan/{id}` |
| `check-plan-draft` (internal) | `{plan}.draft` | |
| `scope` | `{plan}.scope.{id}` | `/check/plan/{id}/scope/{scope}` |
| `check-exec` | `{id}` | `/check/exec/{id}` |
| `check-plan-frozen` (internal) | `{exec}.frozen` | |
| `check-report` | `{exec}.report` | `/check/exec/{id}/report` |

An execution and what is under it lie in the partition of its plan, a plan made from an example schema in `example`. A plan and an execution are renamed by their path (`dmt/core/resource_rename.py`).

**The graph of the tool** (`check/graph`, `check_graph`) is a graph of its own in the form of `project/graph`, under the root `/check`: the node of the tool, **the base resources** (the API systems, the connections and pools, the databases with their canvases: `base_graph(project, root)` of `dmt/core/graph.py`, the same nodes and paths the migration's graph holds), the plans and the executions with their reports. A plan holds its scopes as a database holds its own. Edges: a plan to each database parameter (named by the parameter), to what it is reached through, to a schema it takes rules from. **An execution has no edge to its plan**: it froze it into a resource of its own. So the tool stands alone in an executable holding nothing else: a database is made, reached and read there.

## The apis

| | |
| --- | --- |
| the operators | `etl/op/list`, `etl/step/apply { stepList, value, row? }` |
| plans | `check/plan/list`, `/get { id, version? }`, `/create { name?, paramList?, schema? }`, `/update { id, patch }` (name, description, note, option, the order of the actions), `/remove` |
| versions | `check/plan/save { id, isNewVersion?, note? }`, `/discard`, `/version/list`, `/version/checkout { id, version, isDiscarded? }` ([A document in versions](#a-document-in-versions)) |
| dependencies | `check/plan/localize { id, param, tableList?, choiceList?, isScopeTaken? }`, `/delocalize`, `/depend/rebind { id, param, table, to, column?, side? }`, `/depend/accept`, `/depend/drop` ([Dependencies](#dependencies)) |
| parameters | `check/plan/param/set { id, param }` (added, or bound anew, with its scopes), `/param/remove { id, param }`, `check/plan/table/list { id, param }` (the tables and option sets of concern, each table saying whether an action reads it already and whether it is local), `check/plan/table/get { id, param, table }` (one table defined, with its columns, of concern or not: the table a lookup refers to), `check/plan/table-map/list { id, param }` (of a schema parameter) |
| scopes, suggestions | `scope/*` with the plan as holder ([dmt_core_scope.md](dmt_core_scope.md#the-apis)); `suggest/*` with `{ plan, param }` as a set of tables ([dmt_impl_suggest.md](dmt_impl_suggest.md#the-apis)) |
| actions | `check/plan/action/add { id, add }` ([Actions added](#actions-added)), `/action/get`, `/action/set { id, action, data }`, `/action/inline`, `/action/remove`, `/action/run { id, action, rowMax? }`; `check/action/kind/list`; `check/action/run { spec, rowMax? }` |
| option set mappings | `check/plan/choice/get { id, param, choice }`, `/choice/propose`, `/choice/set`, `/choice/import { param, key, name }` (a mapping of a migration schema parameter copied into the plan under a name of its own, an alias; it keeps `from: { param, key }`), `/choice/remove` |
| executions | `check/exec/list`, `/get`, `/create { plan, name? }`, `/update`, `/run { id, isDetached? }`, `/pause`, `/frozen` (the plan as frozen, with its `view` and `document`), `/receipt { id, action }`, `/outcome/list`, `/report`, `/export { id, format }`, `/remove` |
| the graph | `check/graph` |

Every answer is `{ code, message, data }` ([Answers](dmt_impl_api.md#answers)). From the command line ([dmt_impl_cli.md](dmt_impl_cli.md)):

```sh
dmt check-plan create --schema <schema id> --name "Legacy against Cloud"   # its databases and itself as parameters, an action per table map
dmt check-plan add <plan id> source.new_area target.new_area               # one more action, its rules proposed from the names
dmt check-plan try <plan id> <action id> --rows 50                         # that action now, nothing kept: its receipt
dmt check-plan save <plan id> --new --note "users by sign-in name"          # the changes as a new version (without --new: into the version read)
dmt check-plan versions <plan id>                                          # its versions, the latest first
dmt check-plan checkout <plan id> v1 --discard                             # another version read and changed from then on
dmt check-plan localize <plan id> source                                   # the tables and option sets it uses copied into it
dmt check-exec create <plan id>
dmt check-exec run <execution id>                                          # ctrl-c pauses; run again goes on
dmt check-exec report <execution id>
dmt check-exec outcome <execution id> <action id> --outcome different
dmt check-exec export <execution id> --format yaml
```

## Tests

`backend/tests/test_check_depend.py`: a plan saved into its version and as a new one, nothing to save said, changes thrown away, another version checked out (refused with changes not saved), a version read alone never written; an execution freezing its plan into a resource of its own (where it came from, the view and the document with every definition it used), the version it was made from kept as it was, the plan removed and the execution run still; an execution of changes not saved saying so and locking nothing; a table gone leaving its action out, pointed at another table and back; a column gone leaving its rules out, pointed at another column, its rules dropped, a column of a key not dropped from there; a column changed said until accepted; what is localized needing its database no more, a parameter bound to nothing resolving and not running; what a schema gives localized into the actions; a scope gone narrowing nothing. `backend/tests/test_worker.py`: a task given a worker of each type it names or nothing, two of one type when two answer, an unhealthy worker hired by nobody and asked again later, waiting longer each time up to the max; with one connection on each side one batch at a time, more with more workers (a pool, `workerPerConnection`), `maxConcurrency` still the bound; one database on both sides; a worker that stops answering gives its batch back, not counted as a try, every row checked once; a failure of the batch itself tried again as before; a run waiting while no worker of a side answers; a side none of whose workers answer ending the run at its start. `backend/tests/test_scope.py`: what is of concern of a plan through scopes and their groups, actions added for the pairs suggested with their columns matched, the columns left out. `backend/tests/test_check.py`: a plan made from a schema takes its rules from the table maps; what the plan says wrongly is an error and what is not found is tolerated (a rule or an action left out, the rest run, and frozen so); the active reading follows the head a person chose; the example before and after its migration (what is missing before is the same after, but the row changed on purpose); batches cut when the table is about to be checked, of exact sizes; a run that failed goes on without a batch done twice; the report as an item under its execution and as a file; a filter of the source, and one of the target leaving out the rows it does not keep while a missing row stays missing; rows found by a key (missing, ambiguous, an empty key); every way a column is judged the same, a lookup by the records it refers to included (a pair of columns, AND, OR, NOT, a record not where its lookup says); an action run as a function; the name of what a lookup refers to read through the mock Web API; what the tool writes against the kinds its package declares. The example makes a plan and runs it ([dmt_impl_example.md](dmt_impl_example.md)).
