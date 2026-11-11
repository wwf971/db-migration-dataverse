<!-- Verifications of an execution. Parent document: dmt_impl_execution.md -->

# Verifications: Design

A **verification** checks what an execution did: from what the execution wrote down (its batches, results, id maps: parsed, nothing to be told by hand) and from the target read back. It is an instance of its own, in the folder of its execution, run by the same engine ([The engine](dmt_impl_execution.md#the-engine)), so it is paused, resumed and survives a crash as an execution does. An execution may have several (after a fix, with another sample); one is made while the execution is not running, also on one paused halfway.

```text
execution/{id}/verification/{vid}--{name}/
  verification.yaml   { id, name, execution, executionStatus, option: { sampleRate }, timeCreated }
  journal.jsonl, run.lock, control.json
  result/{step}/      one file per batch: each row compared
  report.yaml         when it completes
```

## Its steps

Derived from the locked plan of the execution (`verification_step_list`), all independent, so they run side by side:

| step | checks |
| --- | --- |
| `verify-set.{pair}` | every row read from the source has a result of the load: loaded, or a dead letter (an exception with its reason); a row read and never loaded is an exception. A table found by columns: every row has its counterpart in the id map, and no key is held by two rows of the target |
| `verify-value.{pair}` | one task per batch: each loaded row (a share of them: `sampleRate`, the same rows on every run of it) is read back from the target by how its table finds rows (the same id, the id map, both ids of an intersect row), and every column compared with what the plan computes again from the source row: the same operators, the same lookups ([A row](dmt_impl_execution.md#a-row)). `overriddencreatedon` is read as `createdon`; times compare as times, numbers as numbers, ids without case |

These are the three patterns of finding a row of the illustration's report (`report-verify`, `matchList`): the same GUID, certain columns (users by `domainname`), the ids of both sides.

## The report

`verification/report`, in the shape of the item `report-verify`: `stat { total, matched, exception }`, `checkList [{ check: set | value, table, target, result, isException }]`, `exceptionList [{ check, table, key, reason }]` (a dead letter, a row not found, each column that differs with its expected and actual value).

## The apis

`verification/create { execution, name, option: { sampleRate } }`, `verification/list`, `verification/get`, `verification/run { isDetached }`, `verification/pause`, `verification/report`.
