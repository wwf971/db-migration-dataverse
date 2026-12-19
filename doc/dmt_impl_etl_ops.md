<!-- The ETL operators: the operators of a value and a pipeline of them, values compared as their type means it, row filters; declared once, read by the backend and by the app; the step editor, the filter editor and the drawing of a pipeline. Used by the migration plan (its table maps, what it compiles to and its execution) and by the check actions of the migration check. Parent document: dmt_impl.md -->

# The ETL Operators: Design

**What is common to everything that carries values from a table to another, or holds the values of one against those of another**, in one module with nothing of a migration or of a migration check in it: `backend/dmt/etl/` and `app/frontend/src/etl/`. Its users:

| user | what it takes |
| --- | --- |
| the migration plan ([dmt_core_mig_plan.md](dmt_core_mig_plan.md#operators)) | the steps of a column of a table map (`stepList`), edited with the step editor, drawn as a pipeline |
| the migration execution ([dmt_impl_execution.md](dmt_impl_execution.md#the-actions-as-steps)) | a row converted column by column through its steps, as the plan compiled them; a record found in the target compared with `value_equal` |
| the check actions ([chk_impl_action.md](chk_impl_action.md#column-rules)) | the same pipelines on the source value (and on the target value), the same comparison, and row filters |

```text
backend/dmt/etl/
  etl_op.yaml       the operators and the conditions, declared once (the renderer reads this file too)
  etl_op.py         the operators of a value (op_{id}), a pipeline of them, a step checked and said in words
  etl_compare.py    two values the same, as their type means it; the type classes
  etl_filter.py     row filters: conditions joined by and / or / not
app/frontend/src/etl/
  etl-op.js              the declaration as the pages use it: what an editor offers, a step and a filter in words
  EtlStepEditor.jsx      the steps of a pipeline edited, with a value tried through them
  EtlFilterEditor.jsx    a row filter edited: nested groups of conditions
  etl-diagram.js, EtlPipelineDiagram.jsx   a pipeline as a drawing of the card diagram framework
```

## A pipeline

**A pipeline is a list of steps (`stepList`), applied in order to one value**; a step is `{ op, ...its parameters, name? }`:

```yaml
stepList:
  - { op: half-width }                    # ０３－１２３４ → 03-1234
  - { op: digits, name: no hyphen }       # 03-1234 → 031234 (name: what a person calls the step)
  - { op: check-length, max: 15 }         # a longer text is refused
```

`step_list_apply(value, stepList, row)` answers the value after the last step. `row` is the source row the value was read from, for the one operator that reads other columns (`format`).

- **A step that refuses a value raises `RowError`** with the reason: the row fails in a migration, cannot be judged in a check. Nothing is cut or guessed silently.
- **No value stays no value**: an operator of a text or of a number leaves nothing as it is, so a pipeline never turns an empty column into an empty text or a zero; only `default`, `const` and `format` (a text built from its template) put a value where there was none.
- **`abandon` (廃棄) ends a pipeline with nothing carried over**: a column not migrated, a column not compared. `step_list_is_abandoned(stepList)` says so, and the users treat the column as left out; it is one concept in both tools, drawn as the same card.
- **`text` only describes** a step in words (a decision not yet written as an operator): it changes nothing, and whoever runs the pipeline lists it as a note. `OP_DESCRIPTIVE` names it.

## The operators

**Declared once, in `etl_op.yaml`**: each operator with its id, its label, its group, the type classes it is for, its parameters, what it does in a sentence, and an example. `etl_op.py` holds a function `op_{id}` per operator; loading the module checks that every declared operator has its function and the reverse, and the tests run the example of each (`tests/test_etl.py`).

| op | for | parameters | does |
| --- | --- | --- | --- |
| `trim` | text | | the spaces at both ends are removed |
| `collapse-space` | text | | every run of spaces (full-width ones too), tabs and line breaks becomes one space, the ends trimmed |
| `lower`, `upper` | text | | letters in lower, upper case |
| `half-width` | text | `isKana?` | full-width letters, digits, signs and spaces become half-width (全角→半角); with `isKana`, katakana too |
| `full-width` | text | `isAscii?` | half-width katakana becomes full-width (半角→全角), a sound mark joined to its letter; with `isAscii`, letters, digits, signs and spaces too |
| `nfkc` | text | | the compatibility form of Unicode: full-width letters and digits half-width, half-width katakana full-width, ㈱ as (株) |
| `digits` | text | | everything but the digits 0 to 9 is removed (`090-1234-5678` → `09012345678`) |
| `replace` | text | `pattern`, `with?`, `isRegex?` | every occurrence of a text, or of a regular expression, replaced |
| `truncate` | text | `length` | the first characters, up to a length |
| `format` | any | `template` | a text built from a template: `{value}`, and `{column}` for any column read of the same row |
| `upn` | text | `domain` or `domainMap { DOMAIN: domain }` | `DOMAIN\user` → `user@domain` |
| `round` | number | `digits?` | a number rounded to so many decimal places |
| `date-only` | time | `zone?` (`+09:00`) | a time as the date it falls on in a zone |
| `string`, `number`, `integer` | any | | the value as a text, a number, a whole number; a text that is none is refused |
| `null-if-empty` | any | | an empty text becomes no value |
| `default`, `const` | any | `value` | a value in the place of none; always one value |
| `check-length` | text | `max` | a longer text is refused; a shorter one goes on unchanged |
| `check-required` | any | | no value is refused |
| `lookup` | id | `column`, `table?` | **of a comparison of a check alone** (`isComparison`): what the record a lookup refers to holds in a column ([chk_impl_pipeline.md](chk_impl_pipeline.md)) |
| `option-label` | choice | | the same: the label of an option instead of its value |
| `map` (`mapping`, `choice`: the same, in the forms the diagrams of a migration write) | any | `map { from: to }`, `onMissing` (`fail`, `null`, `keep`) | a value written as another by a table: what an option set map becomes, inlined |
| `abandon` | any | | the value goes nowhere (廃棄) |
| `text` | any | `name`, `description` | describes a step, changes nothing |

**A type class says what an operator is for** (`typeClassList`: `text`, `number`, `time`, `boolean`, `choice`, `id`). It is not a column type of Dataverse: several column types are of one class (`String`, `Memo` are `text`), and a column type of no class takes the operators that say nothing of types. An operator used on a value of another class is a warning where the pipeline is checked (`step_type_problem`), never refused: a number written as a text and trimmed is a decision a person may take. `step_type_class_after` says the class of the value after a step (`string` makes a text), so the next step is checked against what it really gets.

**A new operator** is a block of `etl_op.yaml` and a function `op_{id}` in `etl_op.py`; the step editor offers it, the documents of the app translate its label (`i18n-ja.js`), and nothing else changes. `isOffered: false` keeps one out of the editor (what only the tool writes); `isComparison: true` keeps one to the comparisons of a check, which read the records and the option sets it needs: `step_check` refuses it anywhere else, and the step editor offers it where it is told so.

## Comparing values

**Two values are the same as the type of their column means it** (`value_equal(expected, actual, kind)`, `etl_compare.py`), not as texts:

| | |
| --- | --- |
| nothing and an empty text | one |
| two times (`DateTime`) | compared as moments: `2026-01-01T00:00:00Z` and `2026-01-01T09:00:00+09:00` are the same; one without a zone is compared as written |
| two numbers | as numbers (`10` and `10.0`) |
| two ids (`Uniqueidentifier`, a lookup) | without case |
| anything else | as it is |

`type_class_of(type)` answers the type class of a column type; `value_order(value, typeClass)` a value as something ordered (a number, a moment, a text), for the conditions *more than* and *less than*.

## Row filters

**A filter says which rows of a table are meant**, as a tree: a condition, or conditions joined by `and`, `or`, `not`, nested as deep as needed. **It is a logic expression whose leaves are conditions** ([dmt_impl_logic.md](dmt_impl_logic.md)): the groups, their judging, their words and their checks are that module's (`dmt/logic`, `components/logic-expr.js`); this module holds the conditions.

```yaml
filter:
  op: and
  itemList:
    - { op: starts-with, column: domainname, value: 'CORP\' }
    - { op: not, itemList: [{ op: is-empty, column: fullname }] }
    - { op: or, itemList: [{ op: eq, column: statecode, value: 0 }, { op: in, column: kind, value: [2, 3] }] }
```

| condition | | for |
| --- | --- | --- |
| `eq`, `ne` | is, is not | any value |
| `gt`, `ge`, `lt`, `le` | more than, at least, less than, at most: in the order of the type | text, number, time |
| `contains`, `starts-with`, `ends-with` | | text |
| `in` | is one of a list | any value |
| `is-empty`, `is-not-empty` | no value or an empty text; a value | any value |

- `filter_eval(node, row, typeByColumn)` judges one row (`logic_eval` with `condition_eval` as the leaf): the value given is read as the type of its column (a number against a number, a moment against a moment). Texts are compared with their case; a condition written with `isCaseIgnored: true` ignores it.
- `not` takes one item, a condition or a group: `not (a or b)` keeps the rows none of them holds for, `not (a and b)` those not all of them hold for.
- `filter_check(node, typeByColumn)` says what is wrong as problems (an unknown column or condition, a condition without its value, a condition a type has no order for); `filter_column_list(node)` the columns it reads, so a reader asks the database for them; `filter_text(node)` the filter in words.
- **A filter is evaluated on the rows read, by the tool**, the same way whatever API system the database speaks. It is not sent to the database: [dmt_impl_TODO.md](dmt_impl_TODO.md) (a filter written into the request where the API can say it).

## In the app

`etl-op.js` reads `etl_op.yaml` itself (bundled as a text), so **an operator declared once is offered by the editors with no list written twice**. The apis `etl/op/list` (the declaration) and `etl/step/apply { stepList, value, row? }` (a pipeline tried on a value: the value after every step, or the step that refused it) serve the same to any other client.

| component | what it is | used by |
| --- | --- | --- |
| `EtlStepEditor` | the steps of a pipeline, in order: an operator chosen from the groups (those not for the type class of the column are listed apart, not hidden), its parameters as fields, a name, moved up and down; under them **a value typed is shown after every step**, by the backend | a column of a table map (`MigPlanDialog.jsx`), a column rule and a key column of a check action (`CheckPlanDialog.jsx`) |
| `EtlFilterEditor` | a filter as nested groups (*All of*, *Any of*, *Not*: the general `LogicEditor`), a condition a line: its column, its condition (those of the type class of the column), its value typed as the column types it; `topAction` holds the conditions said at once of its user | the rows of the source and of the target a check action checks (with the filter drawn under it by `LogicDiagram`) |
| `EtlPipelineDiagram` | a pipeline drawn: the source column, a card per step, the target column; **a check meets in the middle** (the steps of the source value from the left, those of the target value from the right, at the card *the same?*); an abandoned one ends on the Abandon card | the same dialogs, while the steps are edited |

The cards are those of react-doc's card diagram framework (`card-note`, `operator-node`, `operator-abandon` of the migration views of cloud-dev-vis), the same the scenes of a migration plan draw its pipelines with: an operator looks the same wherever it is drawn. `etl-diagram.js` builds the data (`etlPipelineDiagramBuild`), `DiagramStill` draws it, fitted to its place while it is not much wider, scrolled when it is.

`stepText`, `stepListText`, `filterText` say a step, a pipeline and a filter in the language shown (they take the app's `t`). **A condition is a sentence whose word order is the language's**: `{column} {op} {value}` in English, the value before its condition in Japanese (`statecode が 0 と等しい`), `not ({text})` likewise, so the label of a condition is written to stand where its language puts it. `stepProblem` and `filterProblem` say what one lacks before it can be kept, as the backend checks it.

## Tests

`backend/tests/test_etl.py`: every operator declared has its function and the reverse; a declaration holds only the keys it may (a text with a comma in a flow mapping of the yaml file must be quoted, else it is cut into keys); the example of every operator; widths of characters; a time as its date in a zone; a step checked; values compared as their type; conditions and their nesting; what is wrong with a filter. `app/frontend/tests/check.test.mjs`: the declaration as the renderer reads it, a step and a filter in words, an editor's filter and back, the drawing of a pipeline, and that every label has its Japanese.
