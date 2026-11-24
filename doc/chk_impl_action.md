<!-- The check actions of the tool Data check: an action as a function of its parameters, its kinds, how the rows of a source table are chosen, how a row finds its row in the target, how each column of the pair is judged the same, what becomes of a row, the receipt. Parent document: chk_impl.md -->

# Check Actions: Design

**A check action is about one source table and one target table, and is a function**: everything it needs is its parameters, it keeps nothing between two runs of it, and it answers a **receipt**, data of one format saying what it found. A [check plan](chk_impl.md#the-check-plan) is a series of them; one can also be run alone, with its parameters given ([Run as a function](#run-as-a-function)).

| kind (`ACTION_KIND_BY_ID`, `dmt/check/check_action.py`) | what it checks |
| --- | --- |
| `row-compare` | **every row of the source table has its row in the target table, and the two are the same**, column by column: the basic check |
| `row-count` | the source table and the target table hold as many rows (of each, those its filter keeps) |

```text
dmt/check/check_action.py   the kinds: prepare (batches, keys), batch_run (rows judged), the receipt
dmt/check/check_rule.py     how a row is found and how a column is judged, as written and as compiled
dmt/etl/                    the pipelines, the comparison of values, the row filters (dmt_impl_etl_ops.md)
```

## An action as it is written

The item of an action (kind `check-action`, key `{plan}.action.{id}`):

```yaml
kind: row-compare
name: Members                                # empty: "{source table} → {target table}"
source: { param: source, table: new_memberbasic }      # a table of a database parameter of the plan
target: { param: target, table: new_member }
filter: { op: eq, column: statecode, value: 0 }         # which source rows are checked; absent: every row
identify: { from: inline, by: guid }                    # how a source row finds its row in the target
column:                                                 # how each column of the pair is judged the same
  from: inline
  columnList:
    - { source: new_name, target: new_name, compare: same }
    - { source: new_phone, target: new_phone, compare: pipeline, stepList: [{ op: digits }] }
    - { source: createdby, compare: ignore, reason: written by the platform }
batchSize: 500          # optional: its own batch size instead of the plan's
isDisabled: false       # true: left out when the plan runs
note: ''
```

**What an action defines itself is inline; what it takes from a parameter of the plan it names by reference**:

| | inline | by reference |
| --- | --- | --- |
| `identify` | `{ from: inline, by: guid }`, or `{ from: inline, by: key, columnList }` | `{ from: table-map, param, table }`: as the table map of a migration schema parameter matches its rows (`guid`, or `key` with its match columns) |
| `column` | `{ from: inline, columnList: [rule] }` | `{ from: table-map, param, table }`: the rules the table map means ([Rules from a table map](#rules-from-a-table-map)) |
| an option set map of a rule | `{ from: inline, optionList, onMissing }` | `{ from: plan, key }` a map of the plan; `{ from: schema, param, key }` a map of a migration schema parameter |

A reference is followed each time the plan is resolved, so the schema changed is the check changed; *write them into the action* (`check/plan/action/inline`) copies what a reference means into the action, which then stands alone.

## Which rows are checked

`filter` chooses the rows of the source: a condition `column [operator] value`, or conditions joined by `and`, `or`, `not`, nested as deep as needed ([Row filters](dmt_impl_etl_ops.md#row-filters)). A row the filter leaves out is counted (`filtered`) and nothing else. A `row-count` action may filter its target too (`targetFilter`).

## How a row finds its row

| `identify.by` | the row of the target a source row is | when none, when several |
| --- | --- | --- |
| `guid` (the default) | the one with the same id | none: **missing** |
| `key` | the one holding the same values in the key columns: `columnList: [{ source, target, stepList? }]`, the source value through its steps first (a sign-in name written as the name of a user online) | none: **missing**; several: **ambiguous**, an abnormality of the target; a key that is empty or cannot be made: **failed** |

A key is compared as a text, trimmed and without case (as the database itself compares texts); a lookup among the key columns is compared by the id it holds. For a key, the keys of every row of the target are read once when the table is about to be checked ([Batches](chk_impl.md#batches)), with how many rows have none and how many keys several rows share.

## Column rules

**A rule says how one column of the pair is judged the same**: `{ source?, target?, compare, ... }`. A column of the target no rule names is not looked at; a source column without a rule is not compared (the page of the action lists it so).

| `compare` | the pair is the same when | written as |
| --- | --- | --- |
| `same` (the default) | the two values are the same **as the type of the column means it** ([Comparing values](dmt_impl_etl_ops.md#comparing-values)): nothing and an empty text are one, times are moments, ids without case | |
| `pipeline` | the target holds **what the source value becomes through `stepList`**, a pipeline of the ETL operators ([dmt_impl_etl_ops.md](dmt_impl_etl_ops.md)): 全角→半角, digits only, a length. With `targetStepList` the target value goes through steps too before the two are held together (both trimmed and lowered). With no source column the pipeline starts from nothing: a constant expected in the target | `stepList`, `targetStepList?` |
| `lookup` | the two refer to **the same record**: by its id (`by: id`, the default), and with `isNameChecked` by its primary name too; or by its **primary name alone** (`by: name`), when the ids differ on purpose | `lookup: { by, isNameChecked? }` |
| `choice` | the two hold **the same option**: the same value (`by: value`, the default), the same label (`by: label`), or the value the source option is written as by an **option set map** (`by: map`) | `choice: { by, map? }` |
| `ignore` | never: the column is not compared, with the reason kept. It is the operator **Abandon (廃棄)**: a pipeline ending in `abandon` is the same thing, and both are drawn as that card | `reason?` |

- **Every way of comparing is compiled into a pipeline** (`rule_compile`): `same` an empty one, `choice` by map a step `map` holding the table of the map inlined, `choice` by label a `map` of each side from value to label. So a batch judges every column one way (`column_judge`): the source value through its steps, the target value through its own, the two compared by `value_equal`. Only a lookup by name differs: the names are read with the row.
- **The primary name of a lookup** is asked of the database with the row: the Web API answers it as the formatted value of the lookup (`Prefer: odata.include-annotations`), the local database joins the table referred to (`dmt/driver/base.py`: a column read as `{ logical, isLookup, isNameWanted }`, the name under `{logical}@name`).
- **An option set map** is the data item kind a migration schema keeps its maps as (`mig-choice-map`: `{ name, source: { choice }, target: { choice }, optionList: [{ source, target }], onMissing }`). One of the plan lies under the plan (`{plan}.choice.{key}`) and maps an option set of one database parameter to one of another; it is made by taking the two option sets from the database parameters, never from nothing. `onMissing` says what a source value the map has no pair for does: the row cannot be judged (`fail`), it is compared as empty (`null`), or as it is (`keep`). An option set is local (of one column) or global: a rule names the column, the reading says which option set it has.
- What is wrong with a rule is a **problem of the plan**, said with the action and the column: an unknown column, a step that lacks a parameter, an operator used on a value of another type class (a warning), a lookup rule on columns that are not lookups on both sides (a warning: a name is only known of a lookup), an option set map that is missing.

### Rules from a table map

**What the migration writes into a column is what the check expects to find there** (`rule_list_of_table_map`):

| column of the table map | rule |
| --- | --- |
| copied as it is | `same`; a lookup: the same record by its id, or **by its name when the table it refers to is found by key in the migration** (its ids differ) |
| copied through steps | `pipeline` with those steps (a step only described, `text`, is left out and noted) |
| an option set | `choice` through the map it names, of the schema or its own |
| a constant | `pipeline` from nothing: the constant |
| skipped, undecided | `ignore`, with the reason of the schema |

The primary id is not a rule: it is what a row is found by. A table map of an N:N relationship is not checked yet.

### Rules proposed

For a pair of tables of no migration schema, the rules are proposed by **matching the columns of the two tables** (`rule_list_propose`, on the suggestion `column_match`: [dmt_impl_suggest.md](dmt_impl_suggest.md#columns)): a column finds its column by the same logical name, the same but for the prefix of its publisher, the same display name, or names alike, with a type that fits. Each pair is then compared the way its types call for:

| the source column | rule |
| --- | --- |
| matched, a lookup on the target side | `lookup` by its id |
| matched, an option set on both sides | `choice` by its value |
| matched, anything else | `same` |
| matched by more than the same logical name | the same, with a note saying how it was found (*matched to new_preferredcontact: display names alike*) |
| one of the columns left out (by default who made and changed a row, and when: the config `check.columnMatchExcludeList`) | `ignore`: *left out when the columns were matched* |
| one the platform writes itself (`versionnumber`, `importsequencenumber`, …) | `ignore`, with why |
| no column of the target is likely enough; or one of the same name whose type cannot carry its values | `ignore`, with why: a person chooses |

They are written into the action when it is made (unless the columns are not to be matched: then no column is compared yet), and changed freely.

## What becomes of a row

| outcome | |
| --- | --- |
| `same` | its row was found, every compared column the same |
| `different` | its row was found, and a compared column differs: `diff: [{ column, source, expected?, target, actual?, part? }]` (`expected`, `actual`: the values after their steps; `part: name`: the primary names of a lookup) |
| `missing` | no row of the target is its row |
| `ambiguous` | several rows of the target have its key (`targetIdList`, `targetCount`) |
| `failed` | it could not be judged: a step refused a value, or its key is empty (`reason`) |

One line per source row checked, `{ id, outcome, targetId?, key?, diff?, reason? }`. **An action is clean when every row checked is `same`**; a `row-count` when the two counts are equal.

## The spec

**Resolving an action compiles it into its spec**, what a batch runs, with nothing left to look up (`PlanResolver.action_resolve`, `dmt/check/check_plan.py`):

```text
{ id, kind, name,
  source, target: { param, database, databaseName, table: { logical, name, entitySet, primaryId, primaryName }, from },
  filter, filterText, filterTypeByColumn,
  identify: { by, columnList? },   identifyFrom, columnFrom: inline | table-map
  ruleList: the rules as written (those a table map means, when taken from one),
  columnList: [{ id, source, target, compare, judge: equal | ignore, kind, stepList, targetStepList?, lookup?, choice?, label }],
  readSource, readTarget: the columns asked of each side,
  batchSize, noteList }
```

Its tables are those of the **active reading** of each database parameter ([The check plan](chk_impl.md#the-check-plan)). An action that cannot be compiled has no spec and an error among the problems of the plan; the plan does not run until it has none. An execution freezes the specs ([The execution](chk_impl.md#the-execution)).

## The receipt

**What an action answers**, the same whether it ran alone, as a trial or in an execution (`receipt_build`); the format `dmt.check-receipt/1`:

```text
{ format, kind, action: { id, name },
  source, target: { param, database, databaseName, table, tableName },
  identify, filter, filterText, columnList: [{ id, source, target, compare, judge, label }],
  state: pending | running | done | failed,   isClean,   summary,   timeStart, timeEnd,
  rowCount,                                   the rows of the source table when its batches were cut
  count: { read, filtered, checked, same, different, missing, ambiguous, failed },
  columnDiffList: [{ column, count }],        the columns that differ, the most often first
  batchList: [{ index, lo, hi, rowCount, state, count?, timeStart?, timeEnd?, error? }],
  sampleList: { different: [...], missing: [...], ambiguous: [...], failed: [...] },   the first rows of each, up to sampleMax
  keyIndex?: { rowCount, emptyCount, duplicateCount } }       for rows found by key: what the target holds
```

A `row-count` receipt has `count: { sourceRead, sourceCount, targetRead, targetCount }` and both filters. The outcome of every row is not in the receipt: an execution keeps them beside it, read by page (`check/exec/outcome/list`). A receipt is plain data: exported as JSON or YAML inside a [report](chk_impl.md#the-report), drawn by the app ([chk_impl_ui.md](chk_impl_ui.md#the-page-of-an-execution)).

## Run as a function

| api | what is given | what is kept |
| --- | --- | --- |
| `check/action/run { spec: { paramList, choiceMapList?, action, option? }, rowMax? }` | everything: the database parameters (each with what it is reached through), the action as written, the option set maps it names | nothing: the receipt is the answer |
| `check/plan/action/run { id, action, rowMax? }` | an action of a plan, resolved as the plan stands | nothing; `rowMax`: the first rows alone, as one batch: the trial of the page of an action |

`action_run_once(spec, env)` prepares, runs every batch one after the other and builds the receipt. The databases named must exist in the workspace: a table is known by a reading, and a database is reached through a connection.

**A new kind** is a class of `check_action.py` with `prepare`, `batch_run` and `receipt_finish`, added to `ACTION_KIND_LIST`; the plan, the execution and the pages take it from there.
