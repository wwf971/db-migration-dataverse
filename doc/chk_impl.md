<!-- Data check (chk): whether the rows of a source table are in a target table, and the same. Check actions as functions, the check plan (a series of actions on the databases it is given), the check execution (a plan frozen and run in batches), the check report, the tool of the app. The root of the documents chk_impl_{part}.md. Parent document: dmt_impl.md -->

# Data check: Design

**Data check** (検証; `check` in ids, paths and apis, `chk` in the names of its documents) answers one question about two tables: **is every row of the source in the target, and the same?** It is a tool of its own beside the migration ([The tools](dmt_impl_ui.md#the-tools)) and an executable of its own, `DataCheck` ([Build targets](dmt_impl_build.md#build-targets)): it only reads the two databases, and what it finds is data a person exports and shows.

```text
database (source) ─┐  parameters: the databases an action names its tables in, each with
database (target) ─┤  what it is reached through; optionally migration schemas to take rules from
mig-schema ┄┄┄┄┄┄┄┄┤
                   ▼
check-plan ──── actions, each about one source table and one target table:
     │            which rows · how a row finds its row · how each column is judged the same
     │  executed by (frozen)
     ▼
check-exec ──── the plan as it was, run in batches of ranges of ids; per row an outcome
     │  complete
     ▼
check-report ── the receipt of every action: counts, batches, the columns that differ, the first rows
```

| concept | what it is | where |
| --- | --- | --- |
| **check action** | one check of one pair of tables, **a function of its parameters** answering a **receipt** | [chk_impl_action.md](chk_impl_action.md) |
| **check plan** | a series of actions, each fully said, on the databases the plan is given | [below](#the-check-plan) |
| **check execution** | a plan **frozen** and run; survives a pause and a killed process | [below](#the-execution) |
| **check report** | what an execution found: the receipt of every action, an item under the execution once it is complete | [below](#the-report) |

**It is independent of the migration and built on its model.** A check plan needs no migration schema: two databases with a reading of their tables are enough, and its rules are its own. Given a schema, an action takes its rules from a table map by reference, so *what the migration writes* and *what the check expects* are said once. It is also not the check a migration execution does on its own records ([dmt_core_mig_exec.md](dmt_core_mig_exec.md#a-record): created, the same, a conflict): that one judges what a run wrote, as it writes; this one reads both sides afterwards, whoever wrote them.

| part | where | document |
| --- | --- | --- |
| the ETL operators: pipelines, values compared, row filters | `dmt/etl/` | [dmt_impl_etl_ops.md](dmt_impl_etl_ops.md) |
| the actions and their rules | `dmt/check/check_action.py`, `check_rule.py` | [chk_impl_action.md](chk_impl_action.md) |
| the plan | `dmt/check/check_plan.py` | [below](#the-check-plan) |
| the execution and the report | `dmt/check/check_exec.py` | [below](#the-execution) |
| batches by ranges of ids | `dmt/run/id_range.py` | [below](#batches) |
| the graph | `dmt/check/check_graph.py` | [below](#as-resources) |
| the apis, the command line | `dmt/api/api_check.py`, `dmt/cli.py` | [below](#the-apis) |
| the tool | `app/frontend/src/view/Check*.jsx`, `check-data.js`, `graph/check-plan-scenes.js`, `graph/check-plan-scene-edit.js` | [chk_impl_ui.md](chk_impl_ui.md) |

## The check plan

**A plan is its parameters, its actions and its options.** Items of the workspace object, in one partition ([As resources](#as-resources)):

```yaml
# {id}: kind check-plan
name: Legacy against Cloud
paramList:
  - { id: source, type: database, database: ho93…, connection: ho93… }   # or pool: …; neither: the connection the database is bound to
  - { id: target, type: database, database: ho94… }
  - { id: schema, type: mig-schema, schema: ho95… }                       # optional
option: { batchSize: 1000, pageSize: 500, maxConcurrency: 4, sampleMax: 100, retryMax: 3 }
actionIdList: [a1, a2]          # the order of its actions: {id}.action.{action}, kind check-action
```

### Parameters

**A plan is given what it works on, and its actions name it by the id of the parameter**, never by the id of a database: the same plan pointed at another pair of databases is a change of two parameters.

| parameter | what it gives |
| --- | --- |
| `database` | a database instance: the tables and option sets an action may name, and **what it is reached through when the plan runs**: a connection, or a pool (its accounts worked side by side); none said: the connection the database is bound to |
| `mig-schema` | a migration schema: its table maps (how rows are matched, how every column is processed) and its option set mappings, for the actions to take by reference |

- **The tables and option sets of a database parameter are those of its active reading**: every table as it was read last (the head of each canvas, joined) and the option sets as scanned last (`DatabaseObject.reading_active()`, [The active reading](dmt_core_database.md#the-active-reading)). A plan reads nothing itself; to check against the database as it is now, it is read again on its page. The source table and the target table of an action must be found there, else that is an error of the plan.
- A plan made **from a migration schema** (`check/plan/create { schema }`) gets its two databases and the schema as parameters `source`, `target`, `schema`, and an action per table map, each taking its rules by reference.
- A parameter something of the plan uses is not removed.

### Reference or inline

What an action needs beyond its two tables it **takes from a parameter by reference, or defines itself** ([An action as it is written](chk_impl_action.md#an-action-as-it-is-written)): how a row is found and how the columns are judged, from a table map of a schema parameter or written in the action; an option set mapping, one of a schema parameter, one of the plan, or written in the rule.

**An option set mapping of the plan** (`{id}.choice.{key}`, the kind `mig-choice-map` a migration schema keeps its maps as) maps an option set of one database parameter to one of another. It is made by taking the two option sets from the database parameters of the plan (one parameter twice, or two), as their active readings have them, never from nothing; its pairs are proposed by value, then by label (`check/plan/choice/propose`). A map a column of an action names is not removed.

### Resolving, problems

**Resolving a plan follows every reference and compiles every action into its [spec](chk_impl_action.md#the-spec)** (`PlanResolver`): `check/plan/get` answers the plan as written and as resolved, with the problems met. What cannot be resolved is a problem, never an exception: `{ level: error | warning, where, message }`, said with the parameter, the action and the column. An error keeps the plan from running (`isRunnable`); the rest of the plan is still resolved and drawn.

### Options

| option | default | |
| --- | --- | --- |
| `batchSize` | config `check.batchSize`, 1000 | the rows of a batch ([Batches](#batches)); an action may say its own |
| `pageSize` | 500 | the rows read at once inside a batch: where a batch stops when paused |
| `maxConcurrency` | config `check.maxConcurrency`, 4 | the batches going at once |
| `sampleMax` | 100 | the rows of each outcome a receipt carries |
| `retryMax` | 3 | how often a batch is tried again when a database fails |

## The execution

**An execution freezes its plan**: the plan resolved as it stands, every action that is not disabled compiled into its spec, the parameters with what each stands for and which reading every table came from, under a hash (`plan_freeze`, the item `{id}.frozen`, format `dmt.check-plan-frozen/1`). A change of the plan, of a schema it refers to, or a newer reading changes nothing of an execution; a plan with an error is not frozen.

```text
{id}           check-exec          { name, plan: { key, name, hash }, note }
{id}.frozen    check-plan-frozen   the plan as frozen (internal)
{id}.report    check-report        its report: there once it is complete

run/{partition}/{id}/      journal.jsonl, run.lock, control.json, run.log     the engine's
                           prepare/{action}.json            its batches, as they were cut
                           key/{action}.json                for rows found by a key, the keys of the target
                           outcome/{action}/{batch}.jsonl   the outcome of every row of a batch
```

**It is run by the engine of the migration executions** ([dmt_impl_execution.md](dmt_impl_execution.md#the-engine)), so everything said there holds: its state is the replay of its journal, a run is a process of its own (`check/exec/run` starts it and answers), a pause ends the batches going at their next page, a killed run is seen as interrupted, and the next run goes on.

| step | tasks | does |
| --- | --- | --- |
| `connect.{param}` | one | the database of a parameter an action names answers, and as whom |
| `prepare.{action}` | one | the batches of the action are cut, and for rows found by a key the keys of the target read |
| `batch.{action}` | one per batch | the rows of its range are read, filtered, looked for, judged; their outcomes written |

| state | |
| --- | --- |
| `before` | made, not run yet |
| `ongoing` | a run goes |
| `paused` | no run goes and it is not complete: paused by a person, after a crash, or because a batch failed (`reason`) |
| `complete` | every batch done; `isClean` when every action is clean. Its report is written |

**Every batch can be done twice**: it only reads, and its outcomes are one file written whole when it ends, so a batch a killed run left half done is done again and counted once. An execution is never run again from the start: another check of the same plan is another execution.

### Batches

**A table is cut into batches when it is about to be checked, never before**: the plan says only a size (`batchSize`). The prepare step reads the ids of the source table in their order, 5000 at a time, and closes a batch every `batchSize` rows: `{ index, lo, hi, rowCount }`, a batch the rows whose id lies in a range (`range_list_scan`, `dmt/run/id_range.py`). So batches hold as many rows whatever the ids look like, a table of ten rows is one batch, and a filter leaves the cut alone (a batch may check fewer rows than it reads). The migration plan cuts by the same module (`range_list_fixed`: a fixed number of ranges of the id space, decided without reading).

The batches are part of what an action and a plan answer: each batch with its range, its rows, its state and its counts in the receipt, and the execution page draws them as blocks.

## The report

**The report is the receipts of every action of an execution, with their counts summed** (`report_build`; format `dmt.check-report/1`):

```text
{ format, exec: { key, name }, plan: { key, name, hash, versionByKey },
  time, timeStart, timeEnd, state, isComplete, isClean,
  actionCount, actionCleanCount, batchCount,
  count: { read, filtered, checked, same, different, missing, ambiguous, failed },
  option, paramList: [{ id, type, database, name, throughName, reading: { time, tableCount, … }, … }],
  actionList: [receipt] }                       # chk_impl_action.md#the-receipt
```

- **Once the execution is complete it is an item of its own under it** (`{id}.report`, kind `check-report`, the path `/check/exec/{id}/report`), written by the run that completed it. Before that the same data is built from what the runs left so far and marked live (`isLive`), kept nowhere.
- **Exported as JSON or YAML** (`check/exec/export { id, format }`): a file under `export/check-report/` of the workspace, and its text in the answer for the app to save.
- It carries the first rows of each outcome (`sampleMax`); every row is beside the execution (`check/exec/outcome/list { id, action, outcome?, batch?, limit, offset }`).

## As resources

| kind (`react-doc-package/db-migration-tool/type.yaml`) | key | path |
| --- | --- | --- |
| `check-plan` | `{id}` | `/check/plan/{id}` |
| `check-action` | `{plan}.action.{action}` | (a part of its plan) |
| `mig-choice-map` | `{plan}.choice.{key}` | (a part of its plan) |
| `check-exec` | `{id}` | `/check/exec/{id}` |
| `check-plan-frozen` (internal) | `{exec}.frozen` | |
| `check-report` | `{exec}.report` | `/check/exec/{id}/report` |

An execution and what is under it lie in the partition of its plan, a plan made from an example schema in `example`. A plan and an execution are renamed by their path (`dmt/core/resource_rename.py`).

**The graph of the tool** (`check/graph`, `check_graph`) is a graph of its own in the form of `project/graph`, under the root `/check`: the node of the tool, **the base resources** (the API systems, the connections and pools, the databases with their canvases: `base_graph(project, root)` of `dmt/core/graph.py`, the same nodes and paths the migration's graph holds), the plans and the executions with their reports. Edges: a plan to each database parameter (named by the parameter), to what it is reached through, to a schema it takes rules from; an execution to its plan. So the tool stands alone in an executable holding nothing else: a database is made, reached and read there.

## The apis

| | |
| --- | --- |
| the operators | `etl/op/list`, `etl/step/apply { stepList, value, row? }` |
| plans | `check/plan/list`, `/get { id }`, `/create { name?, paramList?, schema? }`, `/update { id, patch }` (name, description, note, option), `/remove` |
| parameters | `check/plan/param/set { id, param }`, `/param/remove { id, param }`, `check/plan/table/list { id, param }` (the tables and option sets of its active reading), `check/plan/table-map/list { id, param }` (of a schema parameter) |
| actions | `check/plan/action/add { id, add }` (`{ from: table-map, param, tableList }` one per table map; `{ source, target, kind? }` one for a pair of tables, its rules proposed; `{ action }` one written whole), `/action/get`, `/action/set { id, action, data }`, `/action/inline`, `/action/remove`, `/action/run { id, action, rowMax? }`; `check/action/kind/list`; `check/action/run { spec, rowMax? }` |
| option set mappings | `check/plan/choice/get { id, param, choice }`, `/choice/propose`, `/choice/set`, `/choice/import { param, key, name }` (a mapping of a migration schema parameter copied into the plan under a name of its own, an alias; it keeps `from: { param, key }`), `/choice/remove` |
| executions | `check/exec/list`, `/get`, `/create { plan, name? }`, `/update`, `/run { id, isDetached? }`, `/pause`, `/frozen`, `/receipt { id, action }`, `/outcome/list`, `/report`, `/export { id, format }`, `/remove` |
| the graph | `check/graph` |

Every answer is `{ code, message, data }` ([Answers](dmt_impl_api.md#answers)). From the command line ([dmt_impl_cli.md](dmt_impl_cli.md)):

```sh
dmt check-plan create --schema <schema id> --name "Legacy against Cloud"   # its databases and itself as parameters, an action per table map
dmt check-plan add <plan id> source.new_area target.new_area               # one more action, its rules proposed from the names
dmt check-plan try <plan id> <action id> --rows 50                         # that action now, nothing kept: its receipt
dmt check-exec create <plan id>
dmt check-exec run <execution id>                                          # ctrl-c pauses; run again goes on
dmt check-exec report <execution id>
dmt check-exec outcome <execution id> <action id> --outcome different
dmt check-exec export <execution id> --format yaml
```

## Tests

`backend/tests/test_check.py`: a plan made from a schema takes its rules from the table maps; what cannot be resolved is a problem of the plan; the active reading follows the head a person chose; the example before and after its migration (what is missing before is the same after, but the row changed on purpose); batches cut when the table is about to be checked, of exact sizes; a run that failed goes on without a batch done twice; the report as an item under its execution and as a file; a filter; rows found by a key (missing, ambiguous, an empty key); every way a column is judged the same; an action run as a function; the name of what a lookup refers to read through the mock Web API; what the tool writes against the kinds its package declares. The example makes a plan and runs it ([dmt_impl_example.md](dmt_impl_example.md)).
