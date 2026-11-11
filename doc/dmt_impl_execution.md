<!-- Executions of a plan: the folder, the journal, the engine, the steps, surviving an abrupt end, parallelism. Parent document: dmt_impl.md -->

# Executions: Design

An **execution** runs one plan. It is a folder of its own; its plan is a locked copy; its state is the replay of its journal. It runs all at once, a phase or a step at a time, is paused or stopped by anyone, and is resumed from what the journal says was done, also after the process running it was killed.

```text
execution/{id}--{name}/
  execution.yaml     { id, name, plan: { id, hash, fileHash, name }, option, timeCreated }
  plan.yaml          the plan as it was when the execution was made: read-only (mode 444)
  journal.jsonl      every event: the truth of what was done
  run.lock           who runs it now: { pid, host, runId, heartbeat }; absent while nothing runs
  control.json       a request to the run: { request: pause | stop, by }
  run.log            what a detached run printed
  data/{extract step}/{p}-b{n}.jsonl      the rows read from the source, one file per batch
  result/{load step}/{batch}.jsonl        what became of each row: { sourceId, targetId, ok, status, code, error }
  idmap/{table}.json                      source id → target id of a table found by columns, with what was not found
  dlq/{step}.jsonl                        the dead letters of a step: refused rows with the reason
  report.yaml                             the run report, written when it completes
  verification/{id}--{name}/              its verifications (dmt_impl_verification.md)
```

## The plan of an execution

`execution/create { plan, name, option }` copies the plan into the folder, makes the copy read-only, and records two hashes: of its content (the plan's own) and of the file. **Every run checks both** and refuses a plan that changed: an execution never runs another plan than the one it was made with. A plan that is not executable makes no execution. Options of the execution: `maxConcurrency`, `taskRetryMax` (over the plan's), `breakpointList`.

## The journal

`journal.jsonl` is only ever appended, a JSON object per line, each written whole with its newline and fsynced (the progress of a task, `task-start` and `task-checkpoint`, is flushed without fsync):

```text
instance-create     the execution made
run-start           { runId, pid, host, scope, option }        run-end { reason, error, stat }
run-interrupted     { runId }: a run found unfinished by the next one
run-pause-request, run-stop-request, breakpoint, note
step-start          { stepId, phase, taskIdList }: the tasks of a step, fixed when it starts
task-start          { attempt }     task-checkpoint { data }     task-done { result }     task-fail { attempt, isFinal, error }
step-done           { stat }        step-fail { error }
```

**The state is never written: it is replayed** (`state_replay`, `dmt/run/instance.py`). A run that started and never said it ended is `interrupted` unless its lock is alive; a task that was running when its run ended is pending again; a task or a step that failed is tried again by the next run.

| status | when |
| --- | --- |
| `created` | no run yet |
| `running` | the last run has not ended and its lock is alive |
| `paused` | the last run ended paused, at a breakpoint, or with its scope reached |
| `stopped`, `failed` | the last run ended so |
| `interrupted` | the last run never said it ended, and its lock is dead |
| `completed` | every step is done |

## Surviving an abrupt end

What happens to each file when the process dies at any instant:

- **A whole file** (a batch, a result, an id map, a report, a lock) is written to a temporary file, fsynced, and renamed over: a reader sees the old file or the new one.
- **The journal**: a reader skips a last line without its newline; the next writer cuts it off before appending.
- **The lock** has a heartbeat (every 2 s). A lock whose process is gone (same host, pid dead) or whose heartbeat is older than 20 s is taken over, and the next run journals `run-interrupted` for the run that held it. A lock alive refuses a second run.
- **What was done but not journaled** is done again ([Idempotent tasks](#idempotent-tasks)).

The test `test_killed_run_resumes_without_duplicates` kills a run (`SIGKILL`) in the middle of its loads, behind a throttled mock, resumes it, and checks the rows, the dead letters, the master table (no key created twice) and a verification.

## The engine

`dmt/run/engine.py` runs any graph of steps, and knows no kind of step: a **handler** per kind gives the tasks of a step when it starts (`task_list`, deterministic from what is done before it, and journaled), runs one (`task_run`, writing what it makes before answering), and finishes the step (`step_finish`, its stat).

```text
loop  take a pause or stop request (control.json, or a signal)
      the tasks finished: task-done, or task-fail and again after 1, 2, 4 … s (taskRetryMax), then the
      step fails and the run pauses: the tasks in flight finish, run-end failed
      the steps whose tasks are all done: step-done; a breakpoint pauses
      the steps whose dependencies are done, within the scope: step-start
      the pending tasks of the running steps, round the steps, up to maxConcurrency in flight (a
      handler may limit its own: task_concurrency)
      nothing running and nothing to start: completed, or the scope reached
```

**Pause**: no new task; the tasks in flight finish; `run-end paused`. **Stop**: the tasks in flight are told (`ctx.is_cancelled()`), stop at their next check, and are done again by the next run. Anyone pauses or stops a run by writing `control.json` (`execution/pause`, `execution/stop`, the ui, another terminal); in the terminal running it, the first ctrl-c pauses and the second stops.

**The scope of a run**: `untilPhase` (the steps of that phase and those before), `untilStep` (that step and what it depends on), `stepLimit` (at most so many steps started: one step at a time), `breakpointList` (a step or a phase after which it pauses). A run ending with its scope reached is `paused`; the next run goes on.

**Where it runs.** In the terminal (`dmt execution run`) in the foreground; from the ui or an api (`execution/run`, `isDetached` by default) as a process of its own (`python -m dmt execution run …`, `run.log`), so the ui answers at once and closing it stops nothing. Progress is read from the journal (`execution/get`, `execution/event/list`). The same on Windows (`dmt/util/process.py`): a detached run is a process group of its own with no window, and whether a lock's process lives is asked of the system (`OpenProcess`), since `os.kill(pid, 0)` there would send it Ctrl+C.

## The steps

`dmt/execution/handler.py`:

| kind | tasks | does |
| --- | --- | --- |
| `check-connection` | one | WhoAmI of a side |
| `check-schema` | source, target | reads the metadata of the tables the plan names and compares what the plan resolved (entity set, primary id, the columns, the navigation of each lookup); a difference fails the step at once (no retry): derive the plan again |
| `extract` | one per id range (`extractPartitionCount`) | a keyset scan of the range, `batchSize` rows a page, each page a batch file and a checkpoint `{ batchList, lastId }`; a resumed task goes on after `lastId` |
| `idmap` | one | reads the match columns of every row of the target, then the rows of the extract of the source through their operators: `idmap/{table}.json` with what is not found and keys held twice |
| `load` | one per batch file | each row through the plan to a write ([A row](#a-row)); the writes of the batch to the driver; `result/{step}/{batch}.jsonl`; at the end `dlq/{step}.jsonl`. `create-missing` loads one batch at a time |
| `fixup` | one per batch | for the rows the load wrote, the columns of phase fixup, by update |

### A row

`dmt/execution/rowop.py`: a column's value is read from the source row (or is the default's value), goes through its operators, and a lookup's goes through its strategy (the same id, or the id map); the write is an upsert by the id (`match: guid`), a create or an update by the id found by key (`create-missing`), an association of both ids (`pair`). A row error (an operator refusing, a lookup not found) and a row the target refuses are both dead letters with the reason. The verification computes rows again with the same code.

### Idempotent tasks

| task | done again |
| --- | --- |
| extract | the same rows from the same `lastId` into the same file names |
| idmap | the same map, written whole |
| load, upsert | the same rows to the same ids |
| load, create-missing | each row is first looked for by its key: a row created by the run that died is found and updated, never created twice |
| load, associate | a second association is a success (`isExisting`) |
| fixup | the same updates |

## Making it fast

- **Side by side.** Steps start as soon as what they depend on is done: every extract at once, the loads of one rank at once; the tasks of all running steps share `maxConcurrency`.
- **Ranges of ids.** An extract reads `extractPartitionCount` ranges of ids at once, each a keyset scan, consistent with the order the database keeps ids in ([Drivers](dmt_impl_connection.md#drivers)).
- **Batched writes.** `$batch` requests of `requestPerBatch` writes, each outside a changeset with `continue-on-error`: one round trip for many rows, a refused row costing nothing to the others.
- **Under the limits.** `maxConcurrency` of a connection bounds its requests in flight (Dataverse online allows 52 concurrent requests per user, 6000 per 5 minutes); 429 waits its `Retry-After`; the stat of each driver (`request`, `throttled`, `retried`, `waitSec`, rows) is journaled with `run-end`, so a rehearsal says how close to the limits it ran.
- **Many accounts.** A pool of connections bound to a side: [below](#working-side-by-side).
- **Plugins.** `bypassPlugin` sends `MSCRM.BypassCustomPluginExecution`, so the plugins of the target do not run per row.
- **Reading back by groups.** A verification reads 50 rows per request.

Raising throughput further (`CreateMultiple` / `UpsertMultiple`; streaming loads behind their extract) is in [TODO](dmt_impl_TODO.md#execution).

### Working side by side

How much an execution does at once is said in two places, neither of them the plan it runs, so both can be changed between runs (`execution/update { id, pool, option }`, refused while it runs):

| | |
| --- | --- |
| `poolBySide: { source?, target? }` | the [connection pool](dmt_impl_connection.md#connection-pools) each side is worked through: every worker as one of its accounts. A side without one is worked through the first connection of its database. A pool must be of the database of its side |
| `option.maxConcurrency` | the tasks in flight at once. Absent: as many as its pools have workers (the larger of the two sides); with no pool, what the plan says |

`execution/get` answers how it would run now (`parallel: { sideBy: { source, target }, taskAtOnce, taskAtOnceFrom }`), and the tasks of every step one by one (`taskList: [{ id, status, attempt, rowCount?, dlq?, error? }]`), which is what a client draws as a map of blocks. The stat journaled with `run-end` names every connection of a pool apart, so a rehearsal says what each account carried.

## The apis

`execution/create { plan, name?, option?, pool? }`, `execution/update`, `execution/list`, `execution/get` (the phases and steps with their progress, the runs, the verifications), `execution/run { id, untilStep?, untilPhase?, stepLimit?, breakpointList?, isDetached }`, `execution/pause`, `execution/stop`, `execution/event/list { id, since, limit }`, `execution/dlq { id, step? }`, `execution/report` (in the shape of the item `report-run`: `stat { total, success, dlq }`, `batchList`, `dlqList`, and per table), `execution/plan`, `execution/note { id, text }`.
