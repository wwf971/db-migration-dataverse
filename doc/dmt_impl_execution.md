<!-- The engine of an execution: the journal, surviving an abrupt end, runs, pauses, per-run steps, the admission of a task and the workers it hires, a task given back; the actions of a plan as its steps; making it fast. What an execution is: dmt_core_mig_exec.md. Parent document: dmt_impl.md -->

# Executions: Implementation

What an execution is to a person (its states, the accounts bound run by run, the rule of a record, the log): [dmt_core_mig_exec.md](dmt_core_mig_exec.md). This document is the machine under it: `dmt/run/` (the engine, which knows no kind of step), `dmt/mig/mig_exec.py` (an execution) and `dmt/mig/mig_exec_handler.py` (the actions as steps).

```text
run/{partition}/{exec}/
  plan.json            the plan as it was when the execution was made: read-only, its hash checked at every run
  journal.jsonl        every event: the truth of what was done
  run.lock             who runs it now: { pid, host, runId, heartbeat }; absent while nothing runs
  control.json         a request to the run: { request: pause | stop, by }
  run.log              what a detached run printed
  outcome/{action}.jsonl   the outcome of every record an action handled
  idmap/{table}.json       source id → target id of a table found by key, with what was not found
  manual/{action}.json     a manual action said done
  exit.json, report.json   ended by a person; the report when it is over
```

## The journal

`journal.jsonl` is only ever appended, a JSON object per line, each written whole with its newline and fsynced (the progress of a task, `task-start` and `task-checkpoint`, is flushed without fsync):

```text
instance-create     { plan }                                    the execution made
run-start           { runId, pid, host, scope, binding }        run-end { reason, error, stat }
run-interrupted     { runId }: a run found unfinished by the next one
run-pause-request, run-stop-request, step-reopen { stepId }, exec-exit, note
step-start          { stepId, taskIdList }
task-start          { attempt, workerList? }     task-checkpoint { data }     task-done { result }     task-fail { attempt, isFinal, error }
task-cancel         a task told to stop             task-requeue { reason, worker }: a task given back, pending again
step-done           { stat }        step-fail { error }
worker-list         { workerList }: the workers of the run     worker-health { workerId, state, failCount, error, timeChecked, timeNextCheck }
```

**The state is never written: it is replayed** (`state_replay`, `dmt/run/instance.py`). A run that started and never said it ended is `interrupted` unless its lock is alive; a task that was running when its run ended, was told to stop or was given back is pending again; a task or a step that failed is tried again by the next run. The workers of the last run are replayed too (`worker_list()`): each with its health as last said, the task it works on now (the workers a running task hired), the tasks it did and the tasks it gave back. `MigExec.state_of` reads it as a person's state: `created` is *before*, `running` *ongoing* (*waiting* while a manual action is), `completed` *exited, finished*, `exit.json` *exited, ended*, anything else *paused* with its reason (`paused`, `failed`, `abnormal`, `crash`, `scope`).

## Surviving an abrupt end

- **A whole file** (an id map, a report, a lock) is written to a temporary file, fsynced, and renamed over: a reader sees the old file or the new one.
- **The journal**: a reader skips a last line without its newline; the next writer cuts it off before appending.
- **The lock** has a heartbeat (every 2 s). A lock whose process is gone (same host, pid dead) or whose heartbeat is older than 20 s is taken over, and the next run journals `run-interrupted` for the run that held it. A lock alive refuses a second run.
- **The outcomes of an action** are appended a page at a time and fsynced, then the checkpoint says how far the file goes (`outcomeSize`). Resumed, what the file holds beyond it (a page done by an attempt that died) is read and cut off: those records are done again and keep the outcome they had (a record created then is still `created`, not `same`).

The test `test_a_killed_run_resumes_without_duplicates` kills a run (`SIGKILL`) in the middle of its records, behind a throttled mock, resumes it, and checks that every record is accounted for once and no key-found master was created twice.

## The engine

`dmt/run/engine.py` runs any graph of steps: a **handler** per kind gives the tasks of a step when it starts (`task_list`, deterministic, journaled), runs one (`task_run`, writing what it makes before answering), and finishes the step (`step_finish`, its stat). It has two users: a migration execution, whose steps are the actions of its plan ([below](#the-actions-as-steps)), and a check execution, whose steps are a connection check per database, then per action the cutting of its batches and the batches themselves as tasks ([chk_impl.md](chk_impl.md#the-execution)). The journal, the lock, pause, stop and resume are the same for both.

```text
loop  take a pause or stop request (control.json, or a signal)
      the tasks finished: task-done, or task-fail and again after 1, 2, 4 … s (taskRetryMax), then the
      step fails and the run pauses: the tasks in flight finish, run-end failed
      the steps whose tasks are all done: step-done
      the steps whose dependencies are done, within the scope: step-start
      the pending tasks of the running steps, up to maxConcurrency in flight, each once its handler
      admits it (task_acquire); while a step of every run (a gate) is not done again, only it and what
      it depends on
      a task given back (TaskRequeue): pending again, its attempt not counted, admitted again after 0.5 s
      nothing running and nothing to start: completed, or the scope reached; nothing running and a
      task not admitted: wait and ask again
```

**Pause** (`pause`): no new task, the tasks in flight finish. **Stop** (`stop`): the tasks in flight are told (`ctx.is_cancelled()`), stop at their next check, and are done again by the next run. A migration execution pauses with a stop: an action checks between its pages, so it ends at the next page with its checkpoint, in seconds, and goes on from it. **Steps of every run** (`reopen_list`: the account checks) are reopened when a run starts (`step-reopen`), and the gate keeps every other task waiting until they are done again. **The scope of a run**: `untilStep`, `stepLimit` (at most so many steps started).

### Admission

**A task starts only once its handler admits it**: `task_acquire(step, task, ctx)` answers a lease (what the task was given: the workers it hired), `LEASE_NONE` when it needs nothing (the default), or `None`: not now. A task not admitted stays pending, journaled as nothing, and the next tasks of its step wait too (they need the same); the tasks of other steps are still offered. An admitted task gets its lease as `ctx.lease`, and `task-start` names what it holds (`lease_describe`: the ids of its workers). The lease is given back by `task_release` however the task ends: done, failed, stopped, given back, or the run ending with it in flight. `maxConcurrency` stays an upper bound of the tasks in flight.

**A task given back** raises `TaskRequeue(reason, worker)`: through no fault of its own it cannot go on (a worker it hired stopped answering). It is journaled `task-requeue`, pending again, its attempt not counted toward `taskRetryMax`, and offered again after half a second, to whoever is hired then. Nothing it did is kept: a handler raising it must hold the rule every task holds, written whole when it ends or done again.

### Workers

`dmt/run/worker.py` is the pool of the workers of a run, knowing nothing of what a task does: **a worker is one account working for one type of work, one task at a time** (a check execution: a database parameter; [chk_impl.md](chk_impl.md#workers)). `WorkerPool.hire(typeList, holder)` answers a worker of each type named, or nothing while one of a type is not free or none of it answers (a type named twice: two workers when two answer, else the one for both); `release` frees them. **Health**: `probe` asks a worker (WhoAmI of its driver) and sets it *healthy* or *unhealthy*, said with a `worker-health` event when it changes; an unhealthy worker is hired by nobody, and a thread of the pool asks it again after `CHECK_BASE_SEC` (2 s), doubled at each failure, at most `checkMaxSec`. The driver a task is given is the worker's behind `WorkerGuard`: a `DriverError` through it asks the worker at once; not answering, the task raises `TaskRequeue`; answering, the error is the task's own and raised as it was. A migration execution does not use it yet: its actions bind a pool per side through `DriverPool` ([below](#the-actions-as-steps)).

**Where it runs.** In the terminal (`dmt mig-exec run`) in the foreground; from the ui or an api (`mig-exec/run`, `check/exec/run`, `isDetached` by default) as a process of its own (`python -m dmt mig-exec run …`, `python -m dmt check-exec run …`, `run.log`), so the ui answers at once and closing it stops nothing. The same on Windows (`dmt/util/process.py`): a detached run is a process group of its own with no window, and whether a lock's process lives is asked of the system, since `os.kill(pid, 0)` there would send it Ctrl+C.

## The actions as steps

Each action of the plan (`action_expand`: its dependencies on groups written out as the actions of those groups) is a step of one task, so `maxConcurrency` is the actions at once. A run opens per side the driver of what is bound (a pool: `DriverPool`, each worker thread one account; a connection; else the first connection of the database) and the first connection of each database for the checks.

| kind | handler does |
| --- | --- |
| `check-connection`, `check-account`, `check-schema`, `check-target` | WhoAmI of the first connection; of every account bound (`TaskFatal` when one does not answer); the tables and columns the plan names read now and compared with what it resolved (a difference fails at once, no retry); a count of the target table |
| `manual` | waits, checking every half second (and whether it is cancelled), for `manual/{action}.json` |
| `idmap-build` | reads the match columns of every row of the target and of the source (5000 a page): `idmap/{table}.json` |
| `batch-migrate` | a keyset scan of its range of ids, a page at a time: each record converted (`values_of`: steps, maps, lookups through the same id or the id map), the target asked for the same ids at once (`row_get_many`; a table found by key: `row_find` per record), then `same` / `conflict` (`diff_of`: every compared column, `createdon` read for `overriddencreatedon`, times as times, numbers as numbers, ids without case) / a `create` with the id of the source; the outcomes appended, the checkpoint `{ lastId, count, pageCount, outcomeSize }`, the abnormality checked (`TaskFatal`: the execution pauses) |
| `batch-fixup` | the records its batch created (its outcomes), read again from the source; the columns of phase fixup compared, then updated: only records this execution created |
| `batch-associate` | the rows of an intersect table in its range: both ids resolved, the association looked for, else made |
| `count-compare` | the records of the source table counted, the outcomes of its actions summed: `isBalanced` |

## Making it fast

- **Side by side.** An action starts as soon as what it depends on is done: every range of a table at once, the tables of one rank at once; all share `maxConcurrency`.
- **Ranges of ids.** A table is cut into ranges in the order the database keeps ids in (`guid_partition_bound_list`, the first two digits of the last group: up to 256 ranges), each a keyset scan, so nothing is read to cut it.
- **One request per page to compare.** The records of a page are asked for in groups of 50 ids per request.
- **Batched writes.** `$batch` requests of `requestPerBatch` writes, each outside a changeset with `continue-on-error`: one round trip for many records, a refused one costing nothing to the others.
- **Under the limits.** `maxConcurrency` of a connection bounds its requests in flight (Dataverse online allows 52 concurrent requests per user, 6000 per 5 minutes); 429 waits its `Retry-After`; the stat of each connection (`request`, `throttled`, `retried`, `waitSec`, rows) is journaled with `run-end`, so a rehearsal says how close to the limits each account ran.
- **Many accounts.** A pool bound to a side: every worker one account ([dmt_core_connection.md](dmt_core_connection.md)).
- **Plugins.** `bypassPlugin` of a connection sends `MSCRM.BypassCustomPluginExecution`, so the plugins of the target do not run per record.

Raising throughput further (`CreateMultiple`; reading the next page while the last is written) is in [TODO](dmt_impl_TODO.md#execution).

## The apis

[dmt_core_mig_exec.md](dmt_core_mig_exec.md#the-apis).
