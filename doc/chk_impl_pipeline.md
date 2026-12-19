<!-- A column compared through steps (compare: pipeline) as an expression that answers whether the column is the same: comparisons of a source value and a target value, each through its steps, joined by AND / OR / NOT; values of different types; the records a lookup refers to read by a step; the label of an option; what a difference says; what cannot be judged; how it is written, compiled, read and judged in python and Rust; the form, the drawing of a rule and of one pair of rows as it was judged. Parent document: chk_impl_action.md -->

# A Column Compared Through Steps: Design

**A column compared *Through steps* (`compare: pipeline`, ステップを通す) is an expression that ends in one of two answers: the column is the same (一致), or it is not (不一致), and then how.** Its parts are **comparisons**: the value of one column of the source through its steps, a test, the value of one column of the target through its own. One comparison is the usual rule; several are joined by AND, OR and NOT (a [logic expression](dmt_impl_logic.md)).

```text
source column ─▶ step ─▶ step ─┐
                               ├─▶ the same? contains? ─┐
target column ─▶ step ─────────┘                        ├─▶ AND / OR / NOT ─▶ Yes: the same
                 … another comparison ──────────────────┘                  └▶ No:  different, and how
```

| what it is for | written |
| --- | --- |
| a code of the source is the code of the record the target refers to | `targetStepList: [{ op: lookup, column: new_code }]` |
| the same through two lookups: the room → its building → its name | two steps `lookup`, one after the other |
| a text holding a number, against a number column | nothing: the two are read as numbers |
| a text holding a label, against an option set column | `targetStepList: [{ op: option-label }]` |
| a code or, when there is none, the name | two comparisons joined by `or` |

## As it is written

```yaml
- { source: new_phone, target: new_phone, compare: pipeline, stepList: [{ op: digits }] }          # one comparison
- source: new_deptcode                       # a text
  target: new_deptid                         # a lookup
  compare: pipeline
  stepList: [{ op: trim }]
  targetStepList: [{ op: lookup, column: new_code }]
- source: new_deptcode
  target: new_deptid
  compare: pipeline
  match:                                     # several: each names its own columns
    op: or
    itemList:
      - { source: new_deptcode, target: new_deptid, targetStepList: [{ op: lookup, column: new_code }] }
      - { source: new_deptname, stepList: [{ op: nfkc }], test: contained, target: new_deptid, targetStepList: [{ op: lookup, column: new_name }] }
```

| key of a comparison | |
| --- | --- |
| `source`, `target` | its columns, of the two tables of the action; in an expression each comparison says its own. No `source`: a constant, its first step `const` |
| `stepList`, `targetStepList` | the steps of each value, in order ([operators](dmt_impl_etl_ops.md#the-operators)) |
| `test` | `same` (the default), `contains` (the source value contains the target's), `contained` (the other way round); the last two as texts, case counted |
| `as` | what the two values are read as before they are held together: `text`, `number`, `time`, `boolean`, `id`; absent, [as their types call for](#values-of-two-types) |

- **A rule that is one comparison of its own two columns is written without `match`**, as every plan written before has it (`pipelineRuleOf` of `view/check-pipeline.js` writes it so). `source` and `target` of the rule stay what the rule is of: the column a difference is said of, whatever its comparisons name.
- `match` and the keys of one comparison are never both there: with `match`, the others are dropped when the rule is written.
- **Two steps are of a comparison and of nothing else** (`isComparison` in `etl_op.yaml`): they read what only a check has at hand. A migration plan, and the key a row is found by, refuse them.

| step | |
| --- | --- |
| `lookup { column, table? }` | **the value is a lookup: what the record it refers to holds in `column`**. `table` names one of the tables of a lookup of several. When that column is a lookup too, another such step goes on to its record, as deep as needed. A lookup of nothing is nothing |
| `option-label` | the value is an option: its label, as its option set was read |

## Values of two types

**The two sides may be of any types.** After their steps, both are read as one type class, which is said on the card of the test (`compare_class_of`):

| the two values | read as |
| --- | --- |
| of one class | that class |
| a text and a number, an option, a time, a yes-or-no, an id | the other's: `10.0` is the number 10, `2026-01-01` the moment, `{ID}` the id without case |
| an option and a number | numbers |
| a number and a yes-or-no | yes or no (1, 0) |
| two that nothing joins (a time and a number) | texts, and a warning: they may never be the same |

**A value that is none of it** (a text `L-20` against a number) **is a difference, not a refusal**, and says so. Nothing and an empty text are one. `as` overrides the reading (two texts `20` and `020` held as numbers). Only *Through steps* reads across types: *The same value* keeps holding values as the type of the column does, and warns.

## A difference

A difference has the shape every way of comparing has ([What becomes of a row](chk_impl_action.md#what-becomes-of-a-row)): `{ column, source, expected?, target, actual? }` (what each side was, what it came to), and beside it **its kind** (`why`, with `as`):

| `why` | |
| --- | --- |
| `value` | both have a value, and they differ |
| `source-empty`, `target-empty` | one side came to nothing |
| `source-unread`, `target-unread` | that value is no number, time or yes-or-no (`as`) |
| `not-contains`, `not-contained` | the test of a part of a text does not hold |

- **Of several comparisons** it is `part: expression`: `expected` and `actual` say the values of those that do not hold, and `testList` every comparison, held or not: `{ sourceText, test, targetText, isSame, source?, expected?, target?, actual?, why?, as, reason? }`.
- **The app says the kind of every difference, whichever way its column is compared** (`src/shared/diff-why.js`, in the list of rows, side by side, a row whole, the sheet of the execution tool): of the other ways it is read off the values kept (*Empty in the target*, *The names differ*, *The records referred to differ*).
- Two rules of one column of the target: each difference says whose it is (`rule`: the id of its rule).

**What cannot be judged**: a step refusing a value (`step-refused`) and a record that is not in its table (`record-not-found`) make a comparison neither true nor false. **The expression is decided without it when it can be** (an OR another comparison of which holds is the same, an AND another of which does not is different); else the row is not judged, with the first reason met ([A row not judged](chk_impl_action.md#a-row-not-judged)).

## Compiled, read, judged

| | python | Rust |
| --- | --- | --- |
| the rule checked, compiled, judged | `dmt/check/check_pipeline.py` | `rust-common/check/src/pipeline.rs`, for the app's Rust version and the execution tool alike (a `PipelineHost` gives it the tables) |
| two values read as one class | `value_same_as`, `value_contains` of `dmt/etl/etl_compare.py` | `rust-common/etl/src/compare.rs` |

- **A plain rule is compiled and judged as it always was** (one comparison, the same value, two values of one class, no new step): `stepList` and `targetStepList`. Any other adds **`match`**, the expression with every comparison compiled (`{ source, sourceName, stepList, test, as, target, targetName, targetStepList, sourceText, targetText }`; `option-label` becomes a `map` of the option set), and **`recordRead`** (`[{ side, key, table, columnList }]`: what its steps read of which table).
- **The records are read a page of rows at a time**, only the columns the steps name: the ids the page's lookups hold, asked in groups, then the ids found in those records, until no step wants more (`pipeline_record_read`). A record is asked once a page.
- **The tables its steps read records of are the plan's own**: copied into it from the database as read when the rule is written, one after another (which table the second lookup refers to is known once the first is there); taken along by a [plan made of others](chk_impl_ui.md#a-plan-made-of-other-plans), an action of the input (`referredList`) and [a folder for the execution tool](chk_impl_run_folder.md). One not found leaves the rule out, as a lookup compared by its records (`pipeline_table_list` names them).
- **An execution tool built before this refuses a plan using it** (an unknown step, said when the plan is read): hand the tool on with the plan.

## Edited

The form (`view/PipelineFields.jsx`, in the dialog of a rule, on the card of a line and on the cards of the scene of a column): **a comparison is a block read from top to bottom**: the source value and its steps, the test and what the values are read as, the target value and its steps. Under a value that is a lookup, *A column of its record* adds that step with the name its record is known by; its column is chosen among those of the table (`EtlStepEditor` with `isComparison` and `tableOf`); under an option, *The label of the option*. *Another, both to hold (AND)* and *Another, either enough (OR)* make it an expression, edited with the general `LogicEditor`, each comparison then choosing its two columns. Under the form, the rule drawn.

In [the scene of the column](chk_impl_ui.md#a-column-compared) a card opens its own part of the form (a step: the steps of its side of its comparison), and a right-click offers a step before or after it, and on the empty canvas another comparison.

## Drawn

`graph/check-pipeline-lanes.js` draws both, from one expression:

- **the rule**: a lane a comparison (on a ground of its own when there are several), the source's value over the target's, the two meeting in the test; a step reading a record is the card of that record (its table, the column), so a chain of lookups reads as the way through the tables; the tests joined (`logicDiagramBuild` of the kit) into *Yes: Same* and *No: Different*;
- **one pair of rows as it was judged** (`trace`: [A row whole](chk_impl_ui.md#a-row-whole)): the same drawing with **the value on every line**, a test that holds green, one that does not red with why, the step that refused amber, and the one answer it came to. Of a row not read again, the values the run kept: what each side was and what it came to.

## Tests

`backend/tests/test_check_pipeline.py` (two types, a lookup, a lookup after a lookup, labels, AND / OR / NOT with one not judged, what is left out, a row whole, a plan composed), run through both backends; its table of values again in `rust-common/etl/src/compare.rs`; an action of it in `test_rust_parity.py` and in the plan of `rust-check-exec/tests/reference_test.py` and `run_folder_test.py`, every row judged the same by the Migration check and the execution tool; `app/frontend/tests/check-pipeline.test.mjs`: the rule written, said and drawn.
