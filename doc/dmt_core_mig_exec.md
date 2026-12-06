<!-- The migration execution: a migration plan frozen into a resource of its own and run; its states, the accounts bound to it run by run, the outcome of every record, what its runs did; its report (the migration execution report) at any moment, written as a file of its own and read again read only. Parent document: dmt_core.md. The engine below it: dmt_impl_execution.md -->

# Migration Execution

A **migration execution** (移行実行, `/mig-exec/{id}`) is **a migration plan frozen into a resource of its own, and run** ([dmt_core_mig_plan.md](dmt_core_mig_plan.md)). It says which version of which plan it was made from, and follows none of it. What it did is **the log of its actions**: each action started, paused, done or failed, each record it handled with its outcome; **its report** says it at any moment, and is written as a file of its own. It can be paused at any moment, given other accounts, and resumed, as many times as needed, until it is over.

## Its plan, frozen

**Made, an execution freezes its plan as it is read then** (`mig-exec/create { plan }`; `plan_freeze` of `dmt/mig/mig_plan.py`) into `{id}.frozen` (kind `mig-plan-frozen`): **a resource of its own, depending on nothing of the plan** ([Frozen by an execution](dmt_core_plan.md#frozen-by-an-execution)):

| | |
| --- | --- |
| `from` | where it came from, said and never followed: `{ plan, planName, versionId, versionNumber, versionCount, isUnsaved, timeSaved }`; no edge in the graph |
| `document` | the plan as a document, its own tables and option sets in it: a plan on its own |
| `view` | the plan as `mig-plan/get` answered it then: what the app draws of it, read only (`mig-exec/frozen`) |
| `compiled` | what it compiled to: operator nodes, actions, groups ([How it runs](dmt_core_mig_plan.md#how-it-runs)): **what the engine runs**, its hash checked at every run |
| `leftOutList`, `dependList`, `problemList` | the table maps left out and why, what was not found as expected, what was said |

A plan with an error is not frozen, nor one with nothing to run. **The version it was made from is kept as it was from then on** (locked): the plan changed afterwards is saved as a new version, and the execution says it came from that version still. Made from changes not saved, it says so (`isUnsaved`) and locks nothing; the app asks first whether to save them. The plan removed, checked out at another version, or changed, changes nothing of an execution: it runs, and is read, as it was frozen.

**An execution made by an earlier version of the tool is said so, never run**: its item of the shape before (`{ name, note, binding, plan: { key, name, versionId, hash }, timeCreated }`, no `{id}.frozen`: it ran a version of a plan of the model before), or its plan frozen in another format than `dmt.mig-plan-frozen/1` (`FROZEN_FORMAT` of `mig_plan.py`). `mig-exec/get` and the list say `isEarlierVersion` beside `problem`, the side panel *made by an earlier version*, and a run is refused with that reason (`exec_version_problem` of `dmt/run/instance.py`, asked first by `MigExec.frozen`), never with *lost the plan it froze* or *changed since*, which stay for an execution of the current shape. It is looked at; to migrate with its plan, a new execution is made.

## Its states

```text
           run                      pause, a failure, an abnormality, a crash
  before ───────▶ ongoing ◀──────────────────────────────────────▶ paused
                     │  every action done            exit │
                     ▼                                    ▼
                  exited: finished              exited: ended, not fully executed
```

| state | when | can |
| --- | --- | --- |
| `before` | made, never run | be bound to accounts, run |
| `ongoing` | a run is going | be paused |
| `paused` | a run ended without everything done: paused by a person, an action failed, an abnormality, a manual action waiting, a crash (`reason` says which) | be bound to other accounts, run again, exit |
| `exited` | `finished`: every action done; or `ended`: a person ended it, what was not done listed | nothing more: a new execution continues |

The state is never written: it is replayed from the journal ([dmt_impl_execution.md](dmt_impl_execution.md#the-journal)), so a process killed at any instant leaves an execution `paused` (`reason: crash`) that runs again from where it was.

## Accounts, bound run by run

An execution is **bound** to what works each side: a connection pool (every account of it a worker) or one connection. **The binding is not the execution's for good**: it is changed whenever no run is going (`mig-exec/bind`), and every run journals the binding it ran with, so the log says which accounts did what. A run with a new binding redoes the `preflight-account` actions first ([dmt_core_mig_plan.md](dmt_core_mig_plan.md#actions)). How many actions run at once: as many as the accounts of the larger side, unless the execution says fewer (`maxConcurrency`).

## A record

Before migrating a record, the target is asked for **a record of the same id** (in one request per page):

| found | outcome | done |
| --- | --- | --- |
| none | `created` | created with the id of the source |
| one, every compared column equal | `same` | nothing: it was migrated already (by an earlier run, or before the tool) |
| one, a column different | `conflict` | **nothing**: logged with each column that differs, its value in the target and the value the migration would write; never overwritten |
| — the record cannot be converted or the target refuses it | `failed` | logged with the reason (a dead letter) |

So **every action can be done again**: done twice, it finds what it created and calls it `same`. A table found by key (`match: key`) is found, not created, unless its map says `write: create`; then the same rule holds for the record its key finds. An association made already is `same`.

## Pausing in the middle of an action

An action works a page at a time, and after each page writes the outcomes of its records, then a **checkpoint**: the last id done and the counts. A pause is taken **between pages**: running actions finish the page they are writing (seconds), write their checkpoint, and stop; the run ends `paused`. Resumed, an action goes on after its last id. A crash may lose a page whose records were written and not yet logged: done again, they are found and are `same`, never written twice.

## What its runs did

**Told from its journal, never kept** (`journal_log` of `dmt/run/run_log.py`, the teller of `dmt/mig/mig_report.py`), as its state is: `mig-exec/get` answers it, so its page shows it while a run goes, and the report carries it ([What the runs did](dmt_impl_execution.md#what-the-runs-did)):

| | |
| --- | --- |
| `runList` | every run: when it started and stopped, where (host, process), how it ended (`completed`, `paused`, `failed`, `interrupted`: ended without saying so, found by the next run), the binding it ran with |
| `logList` | the log: a line per thing the runs did, in their order (made from which version, a run started, its workers, a preflight done, a batch done with its counts, an action failed and tried again or given up, a pause asked, a run ended) |
| `errorList` | every error met, its message whole and the trace of where it was raised |
| record outcomes | per action, one line per record: `{ id, outcome, targetId?, reason?, diff? }` (`mig-exec/outcome/list { id, action?, table?, outcome? }`) |
| the counts | per action, table and run: created, same, conflict, failed |

## Its report

**The migration execution report** (移行実行レポート; `dmt/mig/mig_report.py`, format `dmt.mig-report/1`) **is what an execution did, at any moment of it**, whatever its state (not run yet, going, paused, failed, over), and says that state:

```text
{ format: dmt.mig-report/1, exec: { key, name, note, timeCreated }, from: { plan, planName, versionNumber, isUnsaved },
  time, timeStart, timeEnd, state, reason, detail, isComplete, isClean, problem?,
  progress: { actionDone, actionTotal }, count: { created, same, conflict, failed },
  tableList: [{ key, source, target, created, same, conflict, failed }],   # the records of each table map
  groupList, actionList,                                                    # every action with its state and counts
  paramList, binding, leftOutList,                                          # its databases, what worked them, what was left out
  runList, logList, errorList, processLog,                                  # what the runs did
  bundle?: { plan, exec } }                                                 # of a report written as a file
```

- **Once the execution is over it is an item of its own under it** (`{id}.report`, kind `mig-report`, the path `/mig-exec/{id}/report`), written by the run that ended it (or by *Exit*). Before that the same data is built from what the runs left so far, marked live (`isLive`), kept nowhere (`mig-exec/report`).
- **Written as a file of its own at any moment, complete or not** (`mig-exec/export { id, isPlan?, isExec?, container?, path?, fileName? }`; `dmt/run/report_file.py`, shared with the migration check: [A report as a file](dmt_impl_execution.md#a-report-as-a-file)): a pack of kind `mig-report`, the report as it is then, and as the person chooses, each on its own, **the plan as frozen** (`.plan`) and **the execution as it was** (`.exec`: what its page drew then, and its run folder: every record's outcome; a zip). `mig-exec/export/size` says what the execution would add before it is chosen.
- **A report read from a file is a resource of its own, read only** (opened as External or imported: [dmt_impl_file.md](dmt_impl_file.md)): `/mig-report/{key}` (the list `/mig-report`), its plan as frozen (`mig-report/plan`), its execution as it was (`/mig-report/{key}/exec`, `mig-report/exec`), the outcomes of its records read from the run folder it carries (`mig-report/outcome/list`). **It says, and follows none of it**: which execution it is of, where its plan came from, on which databases it ran; it names nothing, so the graph has no edge from it. An imported one is removed (`mig-report/remove`), one opened is closed.

## Where it is kept

```text
{id}           mig-exec          { name, from, hash, binding, maxConcurrency?, abnormal?, exited?, note, timeCreated }
{id}.frozen    mig-plan-frozen   the plan as frozen: a resource of its own (internal)
{id}.report    mig-report        its report, once it is over

run/{partition}/{id}/            journal.jsonl, run.lock, control.json, run.log
                                 outcome/{action}.jsonl, idmap/{table}.json, manual/{action}.json, exit.json
```

The items lie in the workspace object, in the partition of its plan; the run folder beside it, never in it. A run folder of `real` is kept out of git with the partition. An execution and what is under it are removed together (`mig-exec/remove`); a report written as a file stays where it was written.

## In the app

The page of an execution: its state and why, **where its plan came from** (*Made from* the plan and its version, a link while the plan is there; *The plan as frozen* opens it read only, as a document or as its scenes), the binding (*Bind accounts…*, while not going), *Run* / *Pause* / *Exit*, *Export a report…*; the **scenes of the frozen plan coloured by state** (each batch a cell of its group's heatmap, a click on a group showing its actions with their counts, on an action its log and outcomes), with the blocks of its actions above them, **both narrowed by a table scope of each side** as the scenes of a plan are ([dmt_core_mig_plan.md](dmt_core_mig_plan.md#in-the-app); remembered as the view `mig-exec:{id}:source` / `:target`); the counts as they go; conflicts and failures by table; what the runs did (the runs, the log, the errors: the sections the migration check execution shows, shared); its report. The report of an execution, and one read from a file, is a page of its own (`view/MigReport.jsx`): its state, its figures, the records by table map, what was left out, what the runs did, the plan as frozen, the execution as it was when the file holds it.

## The apis

| | |
| --- | --- |
| executions | `mig-exec/list`, `/get { id }` (state, where its plan came from, actions with their state and counts, runs, log, errors), `/frozen { id }`, `/create { plan, name?, binding?, maxConcurrency? }`, `/update { id, name?, note? }`, `/remove` |
| running | `mig-exec/bind { id, binding: { source?, target? }, maxConcurrency? }`, `/run { id, isDetached? }`, `/pause`, `/exit { id, note? }`, `/manual/done { id, action }`, `/event/list { id, since, limit }`, `/outcome/list { id, action?, table?, outcome?, limit }` |
| its report | `mig-exec/report { id }`, `/export { id, isPlan?, isExec?, container?, path?, fileName? }`, `/export/size { id }` |
| reports read from files | `mig-report/list`, `/get { key }`, `/plan`, `/exec`, `/outcome/list { key, action, outcome? }`, `/remove` |

Implementation: `backend/dmt/mig/mig_exec.py`, `mig_report.py`, `mig_exec_handler.py` over the engine `dmt/run/`. From the command line ([dmt_impl_cli.md](dmt_impl_cli.md)): `dmt mig-exec create | list | show | bind | run | export | exit | done | outcome | log`, `dmt mig-report list | show`.
