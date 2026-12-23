<!-- The check actions of the tool Migration check: an action as a function of its parameters, its kinds, how the rows of each side are chosen (the rows read: every row of the table or a set of rows given by their ids; the conditions keeping some), how a row finds its row in the target (a query answering exactly one row: the same id, the same values of one column or of several, an expression of pairs of columns), how each column of the pair is judged the same, what becomes of a row, the receipt. Parent document: chk_impl.md -->

# Check Actions: Design

**A check action is about one source table and one target table, and is a function**: everything it needs is its parameters, it keeps nothing between two runs of it, and it answers a **receipt**, data of one format saying what it found. A [migration check plan](chk_impl.md#the-check-plan) is a series of them; one can also be run alone, with its parameters given ([Run as a function](#run-as-a-function)).

| kind (`ACTION_KIND_BY_ID`, `dmt/check/check_action.py`) | what it checks |
| --- | --- |
| `row-compare` | **every row of the source table has its row in the target table, and the two are the same**, column by column: the basic check |
| `row-count` | the source table and the target table hold as many rows (of each, those its filter keeps) |

```text
dmt/check/check_action.py   the kinds: prepare (batches, the index of the target), batch_run (rows found and judged), the receipt
dmt/check/check_rule.py     how a row is found and how a column is judged, as written and as compiled
dmt/check/check_pipeline.py a column compared through steps: an expression of comparisons (chk_impl_pipeline.md)
dmt/etl/                    the pipelines, the comparison of values, the row filters (dmt_impl_etl_ops.md)
```

## An action as it is written

An action is a line of the actions of its plan (`actionList` of the plan's document, [chk_impl.md](chk_impl.md#the-check-plan)), in the order they run:

```yaml
id: a1
kind: row-compare
name: Members                                # empty: "{source table} → {target table}"
source: { table: t1, version: 1 }                      # a table of the plan and the version read (chk_impl.md#the-tables-of-a-plan)
target: { table: t2, version: 2 }                      # written to take one in: { param, table } of its database as read,
                                                       # { param, copyOf: source }, { param, from }, { param, definition }
rowSet: { idList: [3f2a…, 9c1e…] }                       # which source rows are read (a row comparison): a set given by
                                                       # their ids, from?; absent: every row of the table
filter: { op: eq, column: statecode, value: 0 }         # which source rows are checked of those read; absent: every row
targetFilter: { op: gt, column: modifiedon, value: '2026-11-01' }   # which rows of the target they are checked against
identify: { from: inline, by: guid }                    # how a source row finds its row in the target: a query answering one row
column:                                                 # how each column of the pair is judged the same
  from: inline
  columnList:
    - { source: new_name, target: new_name, compare: same }
    - { source: new_phone, target: new_phone, compare: pipeline, stepList: [{ op: digits }] }
    - { source: createdby, compare: ignore, reason: written by the platform }
batchSize: 500          # optional: its own batch size instead of the plan's
isDisabled: false       # true: left out when the plan runs
note: ''
expect:                 # what it expects of its two tables: written by the plan, never by hand
  source:
    table: { logical: new_memberbasic, name: 会員基本情報 }
    column: { new_name: { name: 名前, type: String }, new_contactmethod: { name: 連絡方法, type: Picklist, choice: new_contactmethod } }
  target: { table: { logical: new_member, name: 会員情報 }, column: { … } }
```

**An action names what it reads, and says what it expects of it** ([Dependencies](chk_impl.md#dependencies)): its tables by their logical names, of a database parameter; every column it names (in a rule, its key, a condition of its rows) by its logical name, with what is expected of it in `expect` (its display name, its type, its option set, the tables a lookup refers to), written by the plan when the action is written (`expect_update` of `dmt/check/check_depend.py`). A column found not as expected is said (`column-changed`) until a person takes what is found (`check/plan/depend/accept`); one not found leaves out what needs it.

**What an action defines itself is inline; what it takes from a parameter of the plan it names by reference**:

| | inline | by reference |
| --- | --- | --- |
| `identify` | `{ from: inline, by: guid }`, `{ from: inline, by: key, columnList }` or `{ from: inline, by: expression, expression }` ([How a row finds its row](#how-a-row-finds-its-row)) | `{ from: table-map, param, map }`: as the table map of a migration plan parameter finds its records (`guid`, or `key` with its match columns) |
| `column` | `{ from: inline, columnList: [rule] }` | `{ from: table-map, param, map }`: the rules the table map means ([Rules from a table map](#rules-from-a-table-map)) |
| an option set mapping of a rule | `{ from: inline, optionList, onMissing }` | `{ from: plan, key }` a mapping of the plan; `{ from: mig-plan, param, key }` a mapping of a migration plan parameter |

A reference is followed each time the plan is resolved, as the head version of the migration plan holds it, so the migration plan changed is the check changed; *write them into the action* (`check/plan/action/inline`) copies what a reference means into the action, which then stands alone.

## Which rows are checked

**Which rows of the source are read, then which of them are kept.** A row comparison reads **every row of its source table** (the default: batches of ranges of ids, cut by scanning its ids), or **a set of rows given by their ids** (`rowSet`); **each side then says which of the rows it reads are checked, alike**: `filter` of the source, `targetFilter` of the target, each a condition `column [operator] value` or conditions joined by `and`, `or`, `not`, nested as deep as needed ([Row filters](dmt_impl_etl_ops.md#row-filters), a [logic expression](dmt_impl_logic.md)). So a set and conditions work together: the rows of the set its conditions keep.

| rows read | written | batches ([Batches](chk_impl.md#batches)) | a batch reads |
| --- | --- | --- | --- |
| every row of the table | nothing | ranges of ids, cut by scanning the ids when the table is about to be checked (`range_list_scan`) | the rows whose id lies in its range, a page at a time (`row_page`) |
| **a set of rows** | `rowSet: { idList, from? }` (`dmt/check/check_row_set.py`): each id once, lowercased, in the order the database keeps ids; `from` where it came from, said and never followed (`{ kind: exec, exec, execName, outcomeList, time }`: the rows of some outcomes of an execution, [A derived execution](chk_impl.md#a-derived-execution)) | groups of `batchSize` of its ids, nothing read to cut them (`id_list_cut` of `dmt/run/id_range.py`) | the rows of its ids, by their ids (`row_get_many`), a page at a time; **a row the source has no more is not judged** (`failed`, *not in the source any more*), counted read |

A set is written by a person (ids given in the form of the rows of the source, one a line or by commas) or by an execution derived from another; it is **of a row comparison alone** (a row count counts its two tables whole: refused). It is checked when it is written (`row_set_check`: ids of rows, one at least), and compiled into the spec as it is (`rowSet` with its `count`, `rowSetText`). Both ways meet in one place of the action (`source_cut` and `source_pages` of `dmt/check/check_action.py`): what follows (the conditions, finding the row of the target, judging the columns) is the same whichever way a row was read. A trial of an action reading a set reads its first ids.

| | a row comparison | a row count |
| --- | --- | --- |
| `filter` | a source row it leaves out is not read further: counted `filtered` | the source rows counted |
| `targetFilter` | a source row whose row in the target it leaves out is not checked: counted `filteredTarget`. A source row with **no** row in the target is still **missing**: nothing of it is there to leave out, and a missing row is never hidden by a filter | the target rows counted |

So `checked` = `read` − `filtered` − `filteredTarget` (`read`, of a set: the rows asked for, the source having them or not). The rows of the target are judged by its conditions once found (by id, by key or by an expression), on the columns read with them; the index a key or an expression finds rows through is read of every row of the target, whatever its conditions.

**Conditions said at once** (`FILTER_PRESET_LIST` of `view/check-data.js`): a few conditions on columns every table of Dataverse has, offered where the table has the column and added to what the filter says already (and): *changed after a time* (`modifiedon` more than), *not changed since a time* (`modifiedon` at most), *made after a time* (`createdon` more than), *active rows only* (`statecode` is 0). They are conditions like any other, changed in the form afterwards.

## How a row finds its row

**How a row is found (行の特定方法) is a query that answers exactly one row of the target for each source row.** Asked with the values of the source row, it finds one row of the target: its row, then judged column by column. **None is missing** (欠落), **several are ambiguous** (複数該当: an abnormality of the target, said with the rows found, `targetIdList` (the first 20) and `targetCount`), and **a source row whose values it is asked with are empty cannot be asked: not judged** (判定不可, `failed`). It is one of four ways, three forms of the data (`identify.by`):

| the way (as a form offers it) | `identify` | the row of the target a source row is |
| --- | --- | --- |
| **the same id** (同じ GUID; the default) | `{ by: guid }` | the one with the id of the source row |
| **the same value of one column** (同じ列の値（1 つの列）) | `{ by: key, columnList: [{ source, target, stepList? }] }` | the one holding in `target` the value of `source`, the source value through its steps first (a sign-in name written as the name of a user online) |
| **the same values of several columns, all of them** (同じ列の値（複数の列、すべて一致）) | the same, several columns | the one holding the values of every column at once: AND |
| **an expression** (条件式（AND・OR・NOT）) | `{ by: expression, expression }` | the one its expression finds: a [logic expression](dmt_impl_logic.md) whose leaves are pairs of columns `{ source, target, stepList? }`, each the source value (through its steps) held in the target column, joined by AND, OR and NOT (of one item), nested as deep as needed |

- **One column and several are one form of the data**, a key (`key`), told apart for a reader (`IDENTIFY_MODE_LIST` of `view/check-data.js`). A key finds what an AND of its pairs finds, in a form of its own (the one a table map of a migration finds its records by), and differs from it in one thing: a column of a key empty, the key cannot be asked (not judged), where the pair of an AND holds of nothing (missing).
- **Values are compared as a key compares them**, as a text, trimmed and without case (as the database itself compares texts); a lookup among the columns by the id it holds (`key_text_of`, `value_text_of` of `check_action.py`).
- **A key** finds the row of its key (`identify_by_key`): a column of it empty after its steps, the row is not judged (`key-empty`); a step refusing a value, the same (`key-not-made`).
- **An expression is held as sets of rows of the target** (`identify_by_expression`, `identify_set_eval`): a pair holds of the rows holding its source value in its target column, and of none when that value is empty; **AND** the rows every item holds of (the rows of a NOT among its items taken away from those of the others, when there are others), **OR** the rows any item holds of, **NOT** the rows of the target its item does not hold of. A pair whose source value is empty holds of nothing, so the others may still find the row; **only when every source value of its pairs is empty is the row not judged** (`key-empty`, the source columns said); a step refusing a value, `key-not-made`.
- **The index of the target is read once, when the table is about to be checked** ([Batches](chk_impl.md#batches)), and kept beside the batches (`key/{action}.json` of an execution, [The execution](chk_impl.md#the-execution)): of a key, the key of every row (`key_index_build`); of an expression, the value of every row in each column its pairs name, and the ids of every row, what a NOT holds of (`identify_index_build`; read by a batch as sets, made once). With how many rows have no value in them (`emptyCount`) and how many keys several rows share (`duplicateCount`; of an expression, the values of all its columns together, which no expression of them tells apart): `keyIndex` of [the receipt](#the-receipt).
- **Written wrongly or not found**, as a key: an expression naming no pair, or a pair naming no column of a side, is an error of the plan; a column a pair names that its table does not have leaves the action out (`column-missing`, [Column rules](#column-rules)). A not of no item or of several is refused as every logic expression refuses it.

## Column rules

**A rule says how one column of the pair is judged the same**: `{ source?, target?, compare, ... }`. A column of the target no rule names is not looked at; a source column without a rule is not compared (the page of the action lists it so).

| `compare` | the pair is the same when | written as |
| --- | --- | --- |
| `same` (the default) | the two values are the same **as the type of the column means it** ([Comparing values](dmt_impl_etl_ops.md#comparing-values)): nothing and an empty text are one, times are moments, ids without case | |
| `pipeline` | the target holds **what the source value becomes through `stepList`**, a pipeline of the ETL operators ([dmt_impl_etl_ops.md](dmt_impl_etl_ops.md)): 全角→半角, digits only, a length. With `targetStepList` the target value goes through steps too before the two are held together (both trimmed and lowered). With no source column the pipeline starts from nothing: a constant expected in the target. **It is an expression**: values of two types, a column of the record a lookup refers to, the label of an option, *contains*, several comparisons joined by AND, OR and NOT: [chk_impl_pipeline.md](chk_impl_pipeline.md) | `stepList?`, `targetStepList?`, `test?`, `as?`, or `match` |
| `lookup` | the two refer to **the same record**: by its id (`by: id`, the default), and with `isNameChecked` by its primary name too; or by its **primary name alone** (`by: name`), when the ids differ on purpose; or **by the records they refer to** (`by: record`): the record of each, in the table its lookup refers to, holds the same values in columns paired by a [logic expression](dmt_impl_logic.md) (`match`: a pair of columns, several all the same, any of them, not one of them or a group, nested) | `lookup: { by, isNameChecked? }`; `by: record`: `table?: { source?, target? }` (one table of a lookup of several), `match` |
| `choice` | the two hold **the same option**: the same value (`by: value`, the default), the same label (`by: label`), or the value the source option is written as by an **option set mapping** (`by: map`) | `choice: { by, map? }` |
| `ignore` | never: the column is not compared, with the reason kept. It is the operator **Abandon (廃棄)**: a pipeline ending in `abandon` is the same thing, and both are drawn as that card | `reason?` |

- **Every way of comparing is compiled into a pipeline** (`rule_compile`): `same` an empty one, `choice` by map a step `map` holding the table of the map inlined, `choice` by label a `map` of each side from value to label. So a batch judges every column one way (`column_judge`): the source value through its steps, the target value through its own, the two compared by `value_equal`. Only a lookup by name differs: the names are read with the row.
- **A lookup compared by the records it refers to** reads those records, a page of rows at a time: the ids each side's lookups hold in the page, asked of the table each refers to in groups, only the columns its expression pairs (`record_by_read`). Both empty is the same; one side empty is a difference; a record that is not in its table is a row that cannot be judged (`failed`). What differs is said with the pairs that are not the same (`part: record`, `expected` and `actual` the values of each record). The table a lookup refers to is read whether or not it is of concern (`PlanResolver.table_read`): it is not checked, its records are only read. Its first expression is the primary names of the two tables; a pair not complete yet is kept with the action and is a problem of the plan.
- **The primary name of a lookup** is asked of the database with the row: the Web API answers it as the formatted value of the lookup (`Prefer: odata.include-annotations`), the local database joins the table referred to (`dmt/driver/base.py`: a column read as `{ logical, isLookup, isNameWanted }`, the name under `{logical}@name`).
- **An option set mapping** has the shape every plan keeps them in, a migration plan as a migration check plan (a line of `choiceMapList`: `{ key, name, source: { param, choice }, target: { param, choice }, optionList: [{ source, target }], onMissing }`, [Option set mappings](dmt_core_plan.md#option-set-mappings)). One of the plan maps an option set of one database parameter to one of another; it is made by taking the two option sets from the database parameters, never from nothing. `onMissing` says what a source value the mapping has no pair for does: the row cannot be judged (`fail`), it is compared as empty (`null`), or as it is (`keep`). An option set is local (of one column) or global: a rule names the column, the reading says which option set it has.
- What a rule needs and is not there is **an abnormality, the rule left out** (`RuleContext.missing_add`; the spec's `leftOutList`, each with why), the other rules compared: a column of either table that is not defined, the option set whose labels a rule compares, a mapping of a migration plan parameter, a table a lookup refers to, a column of the records referred to. What a rule says wrongly itself is a **problem of the plan**, said with the action and the column: a step that lacks a parameter, an operator used on a value of another type class (a warning), a lookup rule on columns that are not lookups on both sides (a warning: a name is only known of a lookup), a mapping of the plan's own that is not there, a pair of columns of the records referred to that names no column yet. A column of how its rows are found (a key, an expression), or of a condition of the rows checked, that is not there leaves the whole action out: which rows are checked, and how they are found, cannot be judged without it.
- **A column no row answers is never read**, never compared ([Columns no row answers](#columns-no-row-answers)): a party list, a column not valid for read. A rule comparing it is compiled as not compared with a warning; a key, a filter, a step or a pair of columns of the records a lookup refers to needing it is an error.

### Columns no row answers

**Dataverse refuses a whole page whose `$select` names a column no row answers**, so one such column compared made every batch of its action fail and the run pause (*Paused: a batch failed*), and nothing of the action was checked. Which columns they are is decided in one place, `column_unreadable_reason` of `snapshot_format.py`, from the reading ([The active reading](dmt_core_database.md#the-active-reading)):

| the column | examples | what is lost by not reading it |
| --- | --- | --- |
| **not valid for read** (`isValidForRead: false`) | `usergroupid` of `businessunit`, `supportingsolutionid`, `filepointer` of `annotation`, `activedirectoryguid` of `systemuser` | nothing: no API answers it, and the migration cannot read it either |
| **a party list** (type `PartyList`) | `to`, `cc`, `bcc`, `from` of an email; the attendees of an appointment | **who an activity was with**: its parties are rows of `activityparty`, never a value of the row, and they are not verified |
| **calendar rules** (type `CalendarRules`) | `calendarrules` of `calendar` | the rules of a calendar, rows of `calendarrule`: not verified |

**What the check does today:**

- **It never reads one.** A rule proposed for it is `ignore`, with why ([Rules proposed](#rules-proposed)); a rule written comparing it is compiled as not compared (`judge: ignore`, `label` *not compared: why*) **and a warning of the plan**, the rest of the action compared: a plan written before needs no editing to run.
- **What cannot do without it is an error**: a column of the key, of a condition of the rows checked, one a step looks at beside its value (`PlanResolver._unreadable_check`, on the columns the spec reads), a pair of columns of the records a lookup refers to (`_lookup_record_compile`). A plan with an error is never frozen, so it never reaches a batch.
- **It is the platform's, not the plan's**: the tables an action reads are marked from the active reading of their database each time the plan is resolved (`TableResolver.readable_of`), the rules proposed too. A database read again is enough: the tables of the plan are not taken in again, their versions untouched. A reading made before `isValidForRead` was kept knows only the types (party lists, calendar rules), until the database is read again; an execution made before keeps the specs it froze, and fails as before when resumed.

**Its limits** (what is left: [dmt_impl_TODO.md](dmt_impl_TODO.md#migration-check)):

- **A party list is not verified.** An action says a row is the same while its parties differ: an email sent to someone else is *the same*.
- **It is said by the plan alone**: a warning per column, the rule *not compared* (drawn as *Abandon* in the scenes), kept in the plan an execution froze. The result details of an action (its receipt) and the report do not say which columns were not compared, nor why.
- **The parties can be checked by an action of their own**, written by hand: `activityparty` to `activityparty`, its rows found by their ids when the parties were migrated with them, by a key (`activityid`, `partyid`, `participationtypemask`) otherwise. Not tried on a real database yet; the migration itself does not carry parties yet ([Table maps](dmt_core_mig_plan.md#table-maps)).

### Rules from a table map

**What the migration writes into a column is what the check expects to find there** (`rule_list_of_table_map`):

| column of the table map | rule |
| --- | --- |
| copied as it is | `same`; a lookup: the same record by its id, or **by its name when the table it refers to is found by key in the migration** (its ids differ) |
| copied through steps | `pipeline` with those steps (a step only described, `text`, is left out and noted) |
| an option set | `choice` through the mapping it names, of the migration plan or its own |
| a constant | `pipeline` from nothing: the constant |
| skipped, undecided | `ignore`, with the reason the migration plan gives |

The primary id is not a rule: it is what a row is found by. A table map of an N:N relationship is not checked yet.

### Rules proposed

For a pair of tables no table map gives the rules of, the rules are proposed by **matching the columns of the two tables** (`rule_list_propose`, on the suggestion `column_match`: [dmt_impl_suggest.md](dmt_impl_suggest.md#columns)): a column finds its column by the same logical name, the same but for the prefix of its publisher, the same display name, or names alike, with a type that fits. Each pair is then compared the way its types call for:

| the source column | rule |
| --- | --- |
| matched, a lookup on the target side | `lookup` by its id |
| matched, an option set on both sides | `choice` by its value |
| matched, anything else | `same` |
| matched by more than the same logical name | the same, with a note saying how it was found (*matched to new_preferredcontact: display names alike*) |
| one of the columns left out (by default who made and changed a row, and when: the config `check.columnMatchExcludeList`) | `ignore`: *left out when the columns were matched* |
| one the platform writes itself (`versionnumber`, `importsequencenumber`, …) | `ignore`, with why |
| one no row answers, on either side (not valid for read, a party list: [Columns no row answers](#columns-no-row-answers)), matched or of the same name | `ignore`, with why |
| no column of the target is likely enough; or one of the same name whose type cannot carry its values | `ignore`, with why: a person chooses |

They are written into the action when it is made (unless the columns are not to be matched: then no column is compared yet), and changed freely.

## What becomes of a row

| outcome | |
| --- | --- |
| `same` | its row was found, every compared column the same |
| `different` | its row was found, and a compared column differs: `diff: [{ column, source, expected?, target, actual?, part?, why?, as?, testList?, rule? }]`, and **what its other compared columns hold, though nothing is wrong with them** (`same: [{ column, source, target, part?, rule? }]`: the two values as they were read, left out when no column is the same), so a person reading the row elsewhere sees the whole of it and not ＝ (the last four of a difference: [A difference](chk_impl_pipeline.md#a-difference); `expected`, `actual`: the values after their steps; `part: name`: the primary names of a lookup; `part: record`: the two lookups, with the columns of their records that are not the same as `expected` and `actual`) |
| `missing` | no row of the target is its row (`key`: the values it was looked for with, of a key or an expression) |
| `ambiguous` | several rows of the target are found by its key or its expression (`key`, `targetIdList`: the first 20, `targetCount`); **each of those first rows judged against it as if it were its row** (`candidateList: [{ targetId, outcome: same \| different \| failed \| missing, diff?, reason?, cause?, …, isFilteredTarget? }]`: what it would be, `missing` when it was not there as it was read, `isFilteredTarget` when the conditions of the target leave it out; counted nowhere), so a person tells which of them it should be |
| `failed` | it could not be judged (判定不可): its row could not be looked for, or a column could not be compared; why and what of it are in the row (`reason`, `cause`, …: [below](#a-row-not-judged)) |

One line per source row checked, `{ id, outcome, targetId?, key?, diff?, same?, reason?, cause?, column?, side?, value?, step?, columnList?, record?, table?, keyValue?, candidateList? }` (`same` stands after `diff` and before `keyValue`; a candidate of an ambiguous row has its own; python `check_action.py` `row_same_list` and Rust `rust-common/check/src/action.rs` write the same bytes). **A row found through an index (by a key, by an expression) that is not the same keeps what it was looked for with, as the source holds it** (`keyValue: { column: value }`, the columns of its key, of an expression each source column once, before their steps): the key a person knows the row by, beside ids that differ on both sides. **An action is clean when every row checked is `same`**; a `row-count` when the two counts are equal. The rows that are not the same are also answered **side by side** ([chk_impl_ui.md](chk_impl_ui.md#side-by-side)).

### A row not judged

**A row is not judged when the tool cannot say whether it is the same**: neither same nor different, an abnormality of the rules or of the data rather than a difference. Its outcome says why in a sentence (`reason`) and **which case it is (`cause`) with what the case concerns**, so the row can be put right without running anything again (`dmt/check/check_action.py`, `CAUSE_*`, `RowNotJudged`):

| `cause` | when | written into the row |
| --- | --- | --- |
| `key-not-made` | the row is found by a key or an expression, and a step of a column of it refused the value (a sign-in name of a domain `upn` maps to nothing) | `column` (of the source), `value` (the value the step was given), `step: { index, op, name? }` |
| `key-empty` | the row is found by a key, and a column of it is empty (after its steps); by an expression, and every source column of its pairs is | `columnList`: the empty columns of the key; of an expression, its source columns |
| `step-refused` | its row was found, and a step of a compared column refused a value (`check-length` on a text longer than the target keeps, an option set mapping without the value and set to fail) | `column`, `side` (`source`, or `target` for a step of the target's value), `value` (the value the step was given), `step: { index, op, name? }` (absent when the refusal was not of one step), `targetId` |
| `record-not-found` | a lookup compared by the records it refers to (`lookup: { by: record }`, [Column rules](#column-rules)) names a record that is not in the table read | `column`, `side`, `record` (its id), `table`, `targetId` |
| `row-gone` | the action reads a set of rows ([A derived execution](chk_impl.md#a-derived-execution)), and the source has a row of it no more | nothing more: the id is the row |

A value kept in a row is cut after 300 characters. An outcome written before causes were (an execution of an earlier version) has its `reason` alone. The app draws a row not judged as its cause, its reason, and what the cause concerns line by line (`notJudgedOf` of `view/check-data.js`, `RowTable` of `view/CheckReceipt.jsx`).

## The spec

**Resolving an action compiles it into its spec**, what a batch runs, with nothing left to look up (`PlanResolver.action_resolve`, `dmt/check/check_plan.py`):

```text
{ id, kind, name,
  source, target: { param, database, databaseName, table: { logical, name, entitySet, primaryId, primaryName }, from },
  rowSet?: { idList, count, from? }, rowSetText,    the rows read: a set (absent: every row of the table)
  filter, filterText, filterTypeByColumn, targetFilter, targetFilterText, targetFilterTypeByColumn,
  identify: { by, columnList?, expression? },   identifyFrom, columnFrom: inline | table-map
      a key: its columns compiled { source, target, stepList, isSourceLookup, isTargetLookup }; an expression:
      its tree with every pair so compiled, and columnList its pairs in the order they are met
  ruleList: the rules as written (those a table map means, when taken from one),
  columnList: [{ id, source, target, compare, judge: equal | ignore, kind, stepList, targetStepList?, match?, recordRead?, lookup?, choice?, label }],
      a lookup by record: lookup { by: record, match (each pair with its kind), matchText, sourceTable, targetTable, sourceRead, targetRead }
  readSource, readTarget: the columns asked of each side,
  leftOutList: [{ index, source, target, compare, why, kind }]: the rules left out, what they need not found,
  batchSize, noteList }
```

Its tables are **tables of the plan's own**, the version each side names ([The tables of a plan](chk_impl.md#the-tables-of-a-plan)): resolved against them alone, read where each is assumed to be when the plan runs. An action the plan says wrongly has no spec and an error among the problems of the plan; the plan does not run until it has none. An action whose tables, key or conditions are not found has no spec either: it is left out (`isLeftOut`, `leftOutWhy`), the rest of the plan runs. An execution freezes the specs ([The execution](chk_impl.md#the-execution)).

## The receipt

**What an action answers**, the same whether it ran alone, as a trial or in an execution (`receipt_build`); the format `dmt.check-receipt/1`:

```text
{ format, kind, action: { id, name },
  source, target: { param, database, databaseName, table, tableName },
  identify, rowSet?: { count, from? }, rowSetText?, filter, filterText, targetFilter, targetFilterText, columnList: [{ id, source, target, compare, judge, label }],
  state: pending | running | done | failed,   isClean,   summary,   timeStart, timeEnd,
  rowCount,                                   the rows of the source table when its batches were cut (of a set: its ids)
  count: { read, filtered, filteredTarget, checked, same, different, missing, ambiguous, failed },
  columnDiffList: [{ column, count }],        the columns that differ, the most often first
  batchList: [{ index, lo, hi, isSet?, rowCount, state, count?, timeStart?, timeEnd?, error? }],   isSet: a group of ids of a set, no range
  sampleList: { different: [...], missing: [...], ambiguous: [...], failed: [...] },   the first rows of each, up to sampleMax
  keyIndex?: { rowCount, emptyCount, duplicateCount } }       for rows found by key or by an expression: what the target holds
```

A `row-count` receipt has `count: { sourceRead, sourceCount, targetRead, targetCount }` and both filters. The outcome of every row is not in the receipt: an execution keeps them beside it, read by page (`check/exec/outcome/list`). A receipt is plain data: exported as JSON or YAML inside a [report](chk_impl.md#the-report), drawn by the app ([chk_impl_ui.md](chk_impl_ui.md#the-page-of-an-execution)).

## Run as a function

| api | what is given | what is kept |
| --- | --- | --- |
| `check/action/run { spec: { paramList, tableList?, choiceList?, choiceMapList?, action, option? }, rowMax? }` | everything: the database parameters (each with what it is reached through), the tables it reads and the option sets their columns use (or sides `{ param, table }`, taken from the databases as read), the action as written, the option set mappings it names | nothing: the receipt is the answer |
| `check/plan/action/run { id, action, rowMax? }` | an action of a plan, resolved as the plan stands | nothing; `rowMax`: the first rows alone, as one batch: the trial of the page of an action |

`action_run_once(spec, env)` prepares, runs every batch one after the other and builds the receipt. The databases named must exist in the workspace: a table is known by a reading, and a database is reached through a connection.

**A new kind** is a class of `check_action.py` with `prepare`, `batch_run` and `receipt_finish`, added to `ACTION_KIND_LIST`; the plan, the execution and the pages take it from there.
