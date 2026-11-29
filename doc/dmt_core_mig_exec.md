<!-- The migration execution: a plan run, its states, the accounts bound to it run by run, the log of its actions and the outcome of every record. Parent document: dmt_core.md. The engine below it: dmt_impl_execution.md -->

# Migration Execution

A **migration execution** (`/mig-exec/{id}`) runs one plan, as it was when the execution was made. What it did is **the log of its actions**: each action started, paused, done or failed, each record it handled with its outcome. It can be paused at any moment, given other accounts, and resumed, as many times as needed, until it is over.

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

An execution is **bound** to what works each side: a connection pool (every account of it a worker) or one connection. **The binding is not the execution's for good**: it is changed whenever no run is going (`mig-exec/bind`), and every run journals the binding it ran with, so the log says which accounts did what. A run with a new binding redoes the `check-account` actions first ([dmt_core_mig_plan.md](dmt_core_mig_plan.md#actions)). How many actions run at once: as many as the accounts of the larger side, unless the execution says fewer (`maxConcurrency`).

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

## The log

What a person looks at, all from the run folder:

| | |
| --- | --- |
| the journal | runs (`run-start { binding, scope }`, `run-end { reason, stat }`), actions (`action-start`, `action-checkpoint { lastId, count }`, `action-done { stat }`, `action-fail`), pauses and their reasons, notes |
| record outcomes | per action, one line per record: `{ id, outcome, targetId?, reason?, diff? }` |
| conflicts, failures | gathered per table, each with the record, the reason or the columns that differ |
| the stat | per action, group, table and run: created, same, conflict, failed, pages, requests, throttling, per account |

## Where a run is kept

`run/{partition}/{exec}/` of the workspace, beside the workspace object, never in it: the plan as frozen (`plan.json`, read-only, its hash checked at every run), `journal.jsonl`, `run.lock`, `control.json`, `outcome/{action}.jsonl`, `report.json` when it is over. The item of the execution (`mig-exec`, in the partition of its plan) says what it is: `{ name, plan: { key, versionId, hash }, binding, maxConcurrency?, note }`. A run folder of `real` is kept out of git with the partition.

## In the app

The page of an execution: its state and why, the binding (*Bind accounts…*, while not going), *Run* / *Pause* / *Exit*; the **scenes of its plan coloured by state** (each batch a cell of its group's heatmap, a click on a group showing its actions with their counts, on an action its log and outcomes), with the blocks of its actions above them, **both narrowed by a table scope of each side** as the scenes of a plan are ([dmt_core_mig_plan.md](dmt_core_mig_plan.md#in-the-app); the chips *Source* and *Target* in the header of the section, remembered as the view `mig-exec:{id}:source` / `:target`); the counts as they go; conflicts and failures by table; the runs, each with its binding and stat.

## The apis

`mig-exec/list`, `mig-exec/get { id }` (state, actions with their state and counts, runs), `mig-exec/create { plan, name?, binding? }`, `mig-exec/bind { id, binding: { source?, target? }, maxConcurrency? }`, `mig-exec/run { id, isDetached }`, `mig-exec/pause`, `mig-exec/exit`, `mig-exec/manual/done { id, action }`, `mig-exec/event/list { id, since, limit }`, `mig-exec/outcome/list { id, action?, outcome?, limit }`, `mig-exec/remove`. Implementation: `backend/dmt/mig/mig_exec.py` over the engine `dmt/run/`.
