<!-- Logic expressions: AND, OR and NOT over leaves an owner gives the meaning of, nested as deep as needed. The one implementation of such a tree in the tool: its form, the backend module, the renderer module, the editor, the drawing, who uses it and how a new user joins. Parent document: dmt_impl.md -->

# Logic Expressions: Design

**Whatever says *all of*, *any of* or *not* over things of its own is a logic expression, and the tool has one of it.** Its owner gives what a leaf is; the module does the groups: how they nest, how they are judged, said in words, checked, edited and drawn. So a filter of the rows of a table and the columns two records are held together by are the same tree, edited by the same editor and drawn the same way, and nothing of and / or / not is written a second time.

```yaml
op: and                                # all of its items hold
itemList:
  - { column: statecode, op: eq, value: 0 }               # a leaf: its owner's (here a condition of a row filter)
  - op: or                                                  # any one of its items holds
    itemList:
      - { column: modifiedon, op: gt, value: '2026-01-01' }
      - op: not                                             # its one item does not hold
        itemList: [{ column: new_name, op: is-empty }]
```

| | |
| --- | --- |
| a group | `{ op: and \| or, itemList }`: every item holds, at least one holds |
| a not | `{ op: not, itemList: [one] }`: **exactly one item**, and it holds when that item does not |
| a leaf | any object whose `op` is not a logic op: what it says is its owner's |
| nothing | none, `{}`, or a group of no items: it **holds** (a filter of no condition keeps every row) |

Nested no deeper than 12 groups (an editor offers 6).

**NOT takes one item, never several.** A NOT over several would be read as *none of them* (NOR) by one person and *not all of them* (NAND) by another, so several are put in a group inside it and the group says which: `not (a or b)`, `not (a and b)`. A NOT of no item or of several is a problem of its form (*NOT takes exactly one item: put a group inside it to negate several*), which the check says. One of several is never judged (judging it raises an error) nor said as an *and* or an *or*; one of no item is judged as nothing, as any group of no items, and an editor drops it.

## The modules

| | backend | renderer |
| --- | --- | --- |
| where | `backend/dmt/logic/logic_expr.py` | `@wwf971/react-comp-misc/mui/logic-expr.js` |
| judged | `logic_eval(node, leaf_eval)` (a NOT of several: `ValueError`) | `logicEval(node, leafEval)` (a NOT of several throws) |
| judged, saying why | `logic_trace(node, leaf_eval)`: the result of every node, every leaf judged | |
| judged over sets: what of a universe it holds of | `logic_set_eval(node, leaf_set, universe)`: a leaf the set its owner gives, and an intersection (a NOT among its items taken away, so the universe is not walked), or a union, not what its one item leaves of the universe (how a row of a check is found by an expression: the target rows each pair of columns finds) | |
| its leaves | `logic_leaf_list(node)` | `logicLeafList(node)` |
| in words | `logic_text(node, leaf_text, word?)`: `a and (b or c) and not (d or e)` | `logicText(node, leafText, { word })`: `not ({text})` is a template a language words |
| what is wrong | `logic_check(node, leaf_check)`: its form (a NOT of no item or of several among it), then each leaf | `logicProblem(node, leafProblem)`: a NOT of no item or of several (`LOGIC_NOT_PROBLEM`), else the first thing a leaf lacks |
| the same tree, its leaves replaced | `logic_map(node, leaf_map)` | `logicMap(node, leafMap)` |
| as an editor holds it, and back | | `logicEditStart` (a group at the top) / `logicEditEnd` (nothing when it holds nothing, a group of one item as that item; a `not` stays a `not` of its item, and goes when its item is nothing) |
| a group switched to another op | | `logicOpSet(group, op)`: to `not`, several items go into a group of the op they had (`not (a and b)`), one is negated as it is; from `not`, its one item is kept (a group of the op chosen gives its items back, so *and → not → and* comes back as it was) |

Both know no leaf, no migration and no check. The renderer's module is in `@wwf971/react-comp-misc/mui` (react-comp-misc `mui/`), shared with every app (`@react-doc-apps/AGENTS.md`): it imports nothing of an app.

## Edited and drawn

| component | what it is |
| --- | --- |
| `LogicEditor` (`@wwf971/react-comp-misc/mui/LogicEditor.jsx`) | a group as a row of *All of / Any of / Not* (switched by `logicOpSet`), the buttons adding a leaf and a group (greyed out, saying why, while a *Not* holds its one item), its items under it behind a rule at its left and a step in (never a box in a box). `renderLeaf({ leaf, onChange, onRemove })` draws the row of a leaf, `leafNew()` makes one, `leafAddLabel` names its button; `topAction` holds more buttons beside the top group (conditions said at once) |
| `LogicDiagram` (`@wwf971/react-comp-misc/mui/LogicDiagram.jsx`) | the expression drawn with the cards of react-doc's card diagram framework, by the diagram host (`DiagramStill`): the leaves at the left one under another (`card-note`, `leafCardOf(leaf)` says its words), a card of its operator (`AND`, `OR`, `NOT`, `card-label`) to the right of the items of each group at their middle, and the card of what holding means at the right (`result`). Fitted to its place, scrolled when much wider. `logicDiagramBuild` makes the data. `otherwise`: beside what holding means, what not holding means, the expression then ending in one of the two (*Yes*, *No*); `leafY`: where an owner drawing what leads to the leaves wants each |

An expression is drawn under the place it is edited, so what the groups mean is seen while they are made.

## Its users

| owner | its leaves | where |
| --- | --- | --- |
| **row filters**: which rows of a table something is about (a check action's rows of the source and of the target, a row count) | conditions `{ column, op, value?, isCaseIgnored? }` | `dmt/etl/etl_filter.py`, `etl/etl-op.js`, `EtlFilterEditor` ([dmt_impl_etl_ops.md](dmt_impl_etl_ops.md#row-filters)) |
| **a lookup compared by the records it refers to**: two lookups are alike when their records hold the same values | pairs of columns of the two records `{ source, target }`, each the same as its type means it | `dmt/check/check_rule.py`, `check_action.py`, the rule form of a check (`LookupRecordFields`, [chk_impl_action.md](chk_impl_action.md#column-rules)), also in the card of the records in the scene of the column, which draws the expression itself ([chk_impl_ui.md](chk_impl_ui.md#changed-where-it-is-drawn)) |
| **how a row of a check finds its row** (`identify.by: expression`): a query answering one row of the target | pairs of columns `{ source, target, stepList? }`, a pair holding of the rows of the target holding the source value (through its steps) in its target column | `dmt/check/check_rule.py` (written and compiled), `check_action.py` (held as sets of rows: `identify_set_eval`), `identifyText` of `view/check-data.js` ([chk_impl_action.md](chk_impl_action.md#how-a-row-finds-its-row)) |

**A new user** gives what a leaf is (its fields, how it is judged, its words, what it lacks), and uses the module for everything else: its editor is a `LogicEditor` with its leaf row, its drawing a `LogicDiagram` with its leaf card. What the module lacks for it is added to the module, generic, with its test.

## Tests

`backend/tests/test_logic.py`: the groups and their nesting, a group of nothing, the trace, a NOT of one item (judged, said, checked; of several never judged, a problem), words, a check that goes too deep, a map. `app/frontend/tests/logic.test.mjs`: the same in the renderer, the form an editor holds, a group switched to NOT and back, the drawing (leaves at the left in order, a group right of its items, the result at the right, every item joined), the row filter on it, the conditions said at once, a lookup's records in words and kept as written in the scenes of a plan, and that every word has its Japanese.
