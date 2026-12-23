<!-- The output folder of the Migration check execution tool: dmt.check-exec-output/1. Its layout and the names of its folders and files (an action by its place, its kind and its two tables; a batch file by its batch, its attempt and its worker), what each file holds (the manifest, the plan frozen, the result of an action, its rows, a batch file, the batches as they were cut, the log), which file is the truth and which is what it was made from, how every level says which plan it came from, the rules a change of the format keeps. The tool writing it: chk_impl_exec_tool.md. Parent document: chk_impl.md -->

# The Output Folder: `dmt.check-exec-output/1`

**Everything a run of the [Migration check execution tool](chk_impl_exec_tool.md) writes lies in one folder a person chose, as files a person can open**: YAML for what is read by people, JSON lines for rows. The tool keeps nothing anywhere else, so the folder is the run: read again, it says where the run stands ([Gone on with](chk_impl_exec_tool.md#gone-on-with)), what it found, and which plan it came from.

```text
{output}/
  check-exec.yaml                        the manifest: written once, when the run is made
  plan/
    source.zip | source.yaml             the plan file as it was given, byte for byte
    plan.json                            the plan as run: what the hash of the plan is the hash of
    connection/source-01.yaml, target-01.yaml   the connection files as they were given (they hold no secret)
  action/
    001_data_new_lease__new_contract/    an action: its place, its kind, its two tables
      result.yaml                        the result of the action: THE TRUTH of what it found
      rows.jsonl                         every source row it read, a line a row (a data comparison)
      temp/                              what the result was made from
        cut.json                         its batches, as they were cut
        b00000_t01_w03.jsonl             what worker 3 found of batch 0 in its 1st attempt
        b00001_t01_w01.jsonl
        b00001_t02_w04.jsonl             batch 1 tried again, by worker 4
    002_count_businessunit__businessunit/
      result.yaml
      temp/b00000_t01_w01.jsonl
  log/run.jsonl                          what the runs did, a line a thing
  run.lock                               empty: the file a run open on the folder keeps locked (one run at a time)
  export/                                what Export wrote, when no other place was chosen
```

| | |
| --- | --- |
| **the truth** | **the result of each action** (`result.yaml`, with `rows.jsonl`). The state of the run is nothing kept: it is what the results say |
| what the truth was made from | `temp/` of an action: the batch files, merged into the result when every batch is done. They may be removed once the result is written: the result lists every batch with every attempt and how it ended |
| written once | `check-exec.yaml`, `plan/` |
| copies for people | `export/` ([Exported as one file](chk_impl_exec_tool.md#exported-as-one-file)) |
| said, never needed | `log/run.jsonl` |
| no content | `run.lock`: what a run holds its folder with while it is open ([What makes it hold on production](chk_impl_exec_tool.md#what-makes-it-hold-on-production)); it says nothing and may be removed when no run is open |

## Names

| | pattern | |
| --- | --- | --- |
| an action | `{NNN}_{kind}_{source table}__{target table}` | `NNN`: its place among the actions that run, from 001, in three digits at least (as many as the number of actions has). `kind`: **`count`** (a row count, 件数比較) or **`data`** (a row comparison, データ比較). The tables by their logical names, lowercased, letters, digits and `_` alone, 40 characters at most each, two `_` between them |
| a batch file | `b{batch}_t{attempt}_w{worker}.jsonl` | the batch from 00000, the attempt from 01, the worker from 01. **One file is one worker's work on one batch in one attempt**: two workers never write one file, and an attempt never writes over another |

Names are ASCII whatever the tables are called for people (their display names are in the files): a folder copied, zipped or sent keeps them on any system. The manifest says the folder of each action (`actionList[].folder`): a reader goes by that, never by guessing a name.

## The manifest

`check-exec.yaml` is **written once, when the run is made, and never again**: it says what the run is, not where it stands.

```yaml
format: dmt.check-exec-output/1
id: hozdwpittg                       # the run: an id of the tool's own
tool: { name: migration-check-exec, version: 0.1.0 }
timeCreated: '2026-12-11T23:22:02.874+09:00'
by: { host: PROD-APP-01, user: migrator }          # the machine and the account of the system it was made on
plan:
  kind: versioned-plan               # versioned-plan | plan (single)
  id: hozamh69rt
  name: Members and areas
  version: { number: 3, count: 3, alias: as sent, note: '', time: '…', isLocked: true }   # null for a single plan
  hash: 5abb118a0b07…                # sha-256 of the plan as run (plan/plan.json)
  file: { name: pack.zip, hash: ce68e7fb…, container: zip, stored: plan/source.zip,       # the file as given: its sha-256
          integrity: { isLocked: true, isIntact: true, packHash: 3f9a…, packHashLocked: 3f9a…, lockTime: '…', problemList: [] } }
                                     # a pack alone: what it was to its lock (doc/dmt_impl_pack.md#the-check); unlocked { isLocked: false, packHash }
  run: plan/plan.json
side:
  source:
    name: Legacy                     # what the plan calls the side
    connectionList: [{ name: Legacy prod, url: 'http://crm/org', authKind: ntlm, user: 'CORP\migrator', file: plan/connection/source-01.yaml,
                       throughput: { workerPerConnection: auto, rowsPerRequest: auto },   # its two settings as the run had them
                       dopHint: null, workerCount: 4, workerFrom: default }]               # the hint of its database; its workers: said | hint | default
    who: [{ connection: Legacy prod, userId: 25a0…, organizationId: f1c3…, version: 9.1.0.3 }]   # as each connection answered at the start
  target: { … }
option: { workerCount: 4, pageSize: null, retryMax: 3,            # the batches at once; the plan's pageSize (null: not said)
          workerPlanView: { count: 4, limitBy: source, source: [{ workerCount: 4, from: default, used: 4 }], target: [{ workerCount: 8, from: hint, used: 4 }] } }
actionList:                          # the actions that run, in their order
  - { order: 1, id: hozamh6abc, name: Members, kind: row-compare, folder: action/001_data_new_memberbasic__new_member, hash: 4d25…,
      source: { table: new_memberbasic, tableName: 会員基本情報 }, target: { table: new_member, tableName: 会員情報 } }
only: { id: hozamh6abc, order: 3, count: 12, name: Members, isInItemFolder: true }
                                     # of a run of one check item alone (doc/chk_impl_exec_tool.md#one-check-item-alone), else absent:
                                     # which action of the plan (actionList then holds it alone, order 1), its place among
                                     # the actions the plan runs and how many they are; whether the run stands in the folder
                                     # of the check item (its workbook is then written beside the folder of the run)
leftOutList: [{ id, name, kind, why, isDisabled }]     # the actions that do not run, and why
problemList: [{ level: error | warning | note, where, message }]   # what the plan was told when it was compiled; first, of a locked
                                     # pack changed since: { level: error, where: plan file, message: This pack was locked … }
noteList: [ … ]                      # what was said of the plan file (an entry left out, a mapping it lacks)
```

No secret is in it, nor in any file of the folder: a connection is said by its name, its url, how it signs in and as whom.

## The plan, frozen

| file | |
| --- | --- |
| `plan/source.zip` (or `.yaml`) | **the plan file as it was given, byte for byte**: what a person hands on to show what was run |
| `plan/plan.json` | **the plan as run** ([The plan as run](chk_impl_exec_tool.md#the-plan-as-run)): the plan and the version chosen, its actions whole, the mappings its rules name. **Its hash is the hash of the plan**: the sha-256 of this value with its keys sorted and no space (the file itself is indented, for people; a reader hashes the value, not the bytes) |
| `plan/connection/{side}-{nn}.yaml` | the connection files as they were given (`dmt.resource/1`, no secret) |

## The result of an action

`result.yaml` (`dmt.check-exec-action/1`) is **the truth of what an action found**, written whole when the action ends: done (its rows merged), failed (some batch did not end), or stopped. An action going has no result yet, or the one its last run left.

```yaml
format: dmt.check-exec-action/1
run: hozdwpittg
plan: { kind, id, name, version: 3, versionCount: 3, alias: as sent, hash: 5abb118a0b07… }     # the plan it came from
action:                              # what it checks, as it was compiled
  order: 12
  id: hozamh6abc
  name: 区画 → 区画
  kind: row-compare
  hash: 44ece384…                    # the action as the plan says it, with the mappings and options of the plan
  source: { table: new_unit, tableName: 区画 }
  target: { table: new_unit, tableName: 区画 }
  identify: { by: guid }             # of a key: its columnList, each pair with sourceName, targetName (the display names)
  rowSetCount: null                  # of a set of rows: how many
  filter: null, filterText: '', targetFilter: null, targetFilterText: ''
  columnList: [{ id: c0, source: new_name, target: new_name, sourceName: 名前, targetName: 名前, compare: same, judge: equal | ignore, label: the same value }]
  leftOutList: [{ index, source, target, compare, why }]        # the rules left out, what they need not found
  batchSize: 120
state: done                          # done | failed | stopped
isClean: false                       # done, and every row checked the same (a count: as many rows on both sides)
summary: '480 rows checked: 477 same, 3 missing'
error: '…'                           # failed: why
timeStart: '…', timeEnd: '…', timeWritten: '…'
rowCount: 480                        # the rows of the source table when its batches were cut
count: { read: 480, filtered: 0, filteredTarget: 0, checked: 480, same: 477, different: 0, missing: 3, ambiguous: 0, failed: 0 }
columnDiffList: [{ column: new_name, count: 2 }]     # how many rows differ in each column, the most often first
keyIndex: { rowCount, emptyCount, duplicateCount }    # rows found by a key or an expression: what the target holds
rows: { file: rows.jsonl, lineCount: 480, hash: ed38d514… }      # done: its rows, their number, their sha-256
live:                                # the two tables as the databases said they are, when the action was prepared
  source: { table: new_unit, entitySet: new_units, primaryId: new_unitid, columnCount: 14 }
  target: { … }
noteList: [ … ]                      # what was said when it was prepared (a column the database says no row answers: not compared)
batchList:
  - index: 0
    lo: null                         # the rows whose id lies in [lo, hi), in the order the database keeps ids; null: no bound
    hi: 3eb80346-c27a-40b4-8d8c-40081492505d
    rowCount: 120
    isSet: false                     # true: a group of the ids of a set of rows (they are in temp/cut.json)
    state: done                      # done | failed | pending
    attempt: 1                       # the attempt its result is of
    worker: 4
    count: { read: 120, … }
    file: temp/b00000_t01_w04.jsonl
    fileHash: 4805d70a…              # sha-256 of that batch file
    timeStart: '…', timeEnd: '…'
    attemptList:                     # every attempt of the batch, however it ended
      - { attempt: 1, worker: 4, state: done, file: temp/b00000_t01_w04.jsonl, timeStart: '…', timeEnd: '…' }
```

- **A row count** (`kind: row-count`) has `countOfTables: { sourceRead, sourceCount, targetRead, targetCount }` in the place of `rowCount`, `count`, `columnDiffList` and `rows`: the rows of each table, and of them those its conditions keep.
- `checked` = `read` − `filtered` − `filteredTarget`; an action is clean when every row checked is `same`.
- **An attempt** ended `done`, `failed` (its `error` beside it), `stopped`, or was `cut-off` (its file has no last line: the tool closed, the machine stopped). A batch tried three times has three lines there, the last one done.

## The rows of an action

`rows.jsonl` holds **one line for every source row the action read, in the order of its batches**: a JSON object a line.

```text
{"id":"59ca6ef0-7f18-46d3-a272-0c5422dc73ab","outcome":"same"}
{"id":"7e6e9dbe-851d-4a33-a030-130961eeac37","outcome":"different","targetId":"7e6e9dbe-…","diff":[{"column":"telephone1","source":"03-1009-8413","target":"03-0000-0000"}]}
{"id":"563e9bed-4510-4358-acc6-d8f2c74c7ccf","outcome":"missing","key":"user24@example.com"}
{"id":"d4ea65d0-03d7-4684-9f85-58a628518867","outcome":"failed","reason":"its key could not be made: upn: no domain for BRANCH","cause":"key-not-made","column":"domainname","value":"BRANCH\\user05","step":{"index":0,"op":"upn"}}
{"id":"0b7c…","outcome":"filtered"}
```

- **A row that is the same is its id alone** (and `outcome: same`; with `targetId` when it was found by a key or an expression, its row of the target having another id). **A row that is not carries what says why**: what differs column by column (`diff`), **what its other compared columns hold on both sides** (`same`: [What becomes of a row](chk_impl_action.md#what-becomes-of-a-row); what an exported workbook writes in a cell with nothing wrong), the key it was looked for with (`key`, and as the source holds it, `keyValue`), the rows of the target found (`targetIdList`, each judged against it: `candidateList`), why it could not be judged and what that concerns, exactly as the Migration check writes an outcome ([What becomes of a row](chk_impl_action.md#what-becomes-of-a-row), [A row not judged](chk_impl_action.md#a-row-not-judged)). `keyValue`, `candidateList` and `same` were added keys: a folder written before has its rows without them, read the same (a workbook exported of it says ＝ where the values were not kept).
- **Two outcomes are this format's own**, for the rows read and not checked: `filtered` (the conditions of the source leave the row out) and `filtered-target` (those of the target leave its row out; `targetId` says which). So **the lines are the rows read**: `lineCount` = `count.read`, a row is never without a line and never has two.
- `id` comes first and `outcome` second in every line, so a reader may tell the outcome of a line without reading the line whole.
- A row count writes no rows.

## A batch file

`temp/b{batch}_t{attempt}_w{worker}.jsonl` (`dmt.check-exec-batch/1`) is **what one worker found of one batch in one attempt, written as the batch runs**:

```text
{"format":"dmt.check-exec-batch/1","run":"hozdwpittg","planHash":"5abb118a…","action":{"order":12,"id":"hozamh6abc","name":"区画 → 区画","kind":"row-compare"},"actionHash":"44ece384…","batch":{"index":0,"lo":null,"hi":"3eb80346-…","rowCount":120,"isSet":false},"attempt":1,"worker":4,"source":"Legacy prod","target":"Cloud prod","timeStart":"…"}
{"id":"…","outcome":"same"}                                   a line a row, as in rows.jsonl
…
{"end":true,"state":"done","count":{"read":120,…},"columnDiff":{},"timeEnd":"…","rowLineCount":120}
```

| line | |
| --- | --- |
| the first | what the file is: the run, **the hash of the plan and of the action it was run for**, its batch, its attempt, its worker and the connection it worked through on each side |
| a line a row | as [the rows of an action](#the-rows-of-an-action) |
| the last | **how it ended**: `state: done` with its counts, `failed` with its `error`, or `stopped`; and `rowLineCount`, the rows it holds |

- **A file without its last line is an attempt that was cut off**: never read as done, kept where it is, and its batch done again under the next attempt number.
- **A batch file is done when** its first line says this plan and this action, its last line says `done`, and it holds as many rows as its last line says. Only then is its batch kept when an action is run again, and only such files are merged.
- A failed attempt keeps the rows it had judged before it failed, for whoever looks into why; they are never merged.
- A row count writes its two tables counted into the last line of its one batch file (`countOfTables`), and no rows.

## The batches as they were cut

`temp/cut.json` (`dmt.check-exec-cut/1`): `{ run, planHash, actionId, actionHash, batchSize, time, rowCount, batchList: [{ index, lo, hi, rowCount, idList? }] }`. Written when the batches of an action are cut the first time, and **read when the action is run again**, so its batches stay those the files beside it were written for; one of another plan or another action is cut anew. A group of a set of rows carries its ids (`idList`).

## The log

`log/run.jsonl`: a line a thing the runs did, `{ time, kind, … }`, added to and never rewritten: `run-create` and `run-resume` (the tool, the machine, the account, who each connection answered as), `run-unheld` (the folder could not be locked for this run alone), `action-start`, `cut`, `index`, `batch-start`, `batch-end` (its counts), `batch-fail` (its error, the attempt, whether it was the last), `worker-fail`, `stop-asked`, `action-end` (how). Nothing reads it back: a line that cannot be written stops nothing.

## Which plan a result came from

**Every level says the plan it came from, by the hash of the plan as run, and an action by its own hash**:

| level | says | held against ([An output folder examined](chk_impl_exec_tool.md#an-output-folder-examined)) |
| --- | --- | --- |
| the run | `plan.hash` of the manifest; `plan.file.hash` of the file as given | `plan/plan.json` hashed again; `plan/source.*` hashed again; the plan compiled again: its actions and their hashes |
| an action | `plan.hash`, `action.hash` of its result; `rows.hash`, `rows.lineCount` | the manifest; `rows.jsonl` hashed and counted again; `count.read` |
| a batch | `planHash`, `actionHash` of its first line; `fileHash` in the result | the manifest; the batch file hashed again |
| an export | the hash of the plan, and whether everything above held when it was written | |

So a result made from another plan (another version, an action changed since, a folder put together from two runs) is told, and so is one changed since it was written.

## How the format changes

**A folder written by any version is read by every later one**, as the input format is ([How the format changes](chk_impl_input_format.md#how-the-format-changes)): a key added is optional and its absence means what it meant before (still `/1`); anything else is a new number, and a reader meeting a number later than its own refuses the folder, saying to update the tool. The formats inside it (`dmt.check-exec-action/1`, `dmt.check-exec-batch/1`, `dmt.check-exec-cut/1`, `dmt.check-exec-plan/1`) follow the same rule, each on its own.
