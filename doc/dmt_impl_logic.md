<!-- Logic expressions: AND, OR and NOT over leaves an owner gives the meaning of, nested as deep as needed. The one implementation of such a tree in the tool: its form, the backend module, the renderer module, the editor, the drawing, who uses it and how a new user joins. Parent document: dmt_impl.md -->

# Logic Expressions: Design

**Whatever says *all of*, *any of* or *none of* over things of its own is a logic expression, and the tool has one of it.** Its owner gives what a leaf is; the module does the groups: how they nest, how they are judged, said in words, checked, edited and drawn. So a filter of the rows of a table and the columns two records are held together by are the same tree, edited by the same editor and drawn the same way, and nothing of and / or / not is written a second time.

```yaml
op: and                                # all of its items hold
itemList:
  - { column: statecode, op: eq, value: 0 }               # a leaf: its owner's (here a condition of a row filter)
  - op: or                                                  # any one of its items holds
    itemList:
      - { column: modifiedon, op: gt, value: '2026-01-01' }
      - op: not                                             # none of its items holds
        itemList: [{ column: new_name, op: is-empty }]
```

| | |
| --- | --- |
| a group | `{ op: and \| or \| not, itemList }`: every item holds, at least one holds, none holds (`not` over one item: it does not hold) |
| a leaf | any object whose `op` is not a logic op: what it says is its owner's |
| nothing | none, `{}`, or a group of no items: it **holds** (a filter of no condition keeps every row) |

Nested no deeper than 12 groups (an editor offers 6).

## The modules

| | backend | renderer |
| --- | --- | --- |
| where | `backend/dmt/logic/logic_expr.py` | `@wwf971/react-comp-misc/mui/logic-expr.js` |
| judged | `logic_eval(node, leaf_eval)` | `logicEval(node, leafEval)` |
| judged, saying why | `logic_trace(node, leaf_eval)`: the result of every node, every leaf judged | |
| its leaves | `logic_leaf_list(node)` | `logicLeafList(node)` |
| in words | `logic_text(node, leaf_text, word?)`: `a and (b or c) and not (d)` | `logicText(node, leafText, { word })`: `not ({text})` is a template a language words |
| what is wrong | `logic_check(node, leaf_check)`: its form, then each leaf | `logicProblem(node, leafProblem)`: the first thing a leaf lacks |
| the same tree, its leaves replaced | `logic_map(node, leaf_map)` | `logicMap(node, leafMap)` |
| as an editor holds it, and back | | `logicEditStart` (a group at the top) / `logicEditEnd` (nothing when it holds nothing, a group of one item as that item, except `not`) |

Both know no leaf, no migration and no check. The renderer's module is in `@wwf971/react-comp-misc/mui` (react-comp-misc `mui/`), shared with every app (`@react-doc-apps/AGENTS.md`): it imports nothing of an app.

## Edited and drawn

| component | what it is |
| --- | --- |
| `LogicEditor` (`@wwf971/react-comp-misc/mui/LogicEditor.jsx`) | a group as a row of *All of / Any of / None of*, the buttons adding a leaf and a group, its items under it behind a rule at its left and a step in (never a box in a box). `renderLeaf({ leaf, onChange, onRemove })` draws the row of a leaf, `leafNew()` makes one, `leafAddLabel` names its button; `topAction` holds more buttons beside the top group (conditions said at once) |
| `LogicDiagram` (`@wwf971/react-comp-misc/mui/LogicDiagram.jsx`) | the expression drawn with the cards of react-doc's card diagram framework, by the diagram host (`DiagramStill`): the leaves at the left one under another (`card-note`, `leafCardOf(leaf)` says its words), a card of its operator (`AND`, `OR`, `NOT`, `card-label`) to the right of the items of each group at their middle, and the card of what holding means at the right (`result`). Fitted to its place, scrolled when much wider. `logicDiagramBuild` makes the data |

An expression is drawn under the place it is edited, so what the groups mean is seen while they are made.

## Its users

| owner | its leaves | where |
| --- | --- | --- |
| **row filters**: which rows of a table something is about (a check action's rows of the source and of the target, a row count) | conditions `{ column, op, value?, isCaseIgnored? }` | `dmt/etl/etl_filter.py`, `etl/etl-op.js`, `EtlFilterEditor` ([dmt_impl_etl_ops.md](dmt_impl_etl_ops.md#row-filters)) |
| **a lookup compared by the records it refers to**: two lookups are alike when their records hold the same values | pairs of columns of the two records `{ source, target }`, each the same as its type means it | `dmt/check/check_rule.py`, `check_action.py`, the rule form of a check (`LookupRecordFields`, [chk_impl_action.md](chk_impl_action.md#column-rules)) |

**A new user** gives what a leaf is (its fields, how it is judged, its words, what it lacks), and uses the module for everything else: its editor is a `LogicEditor` with its leaf row, its drawing a `LogicDiagram` with its leaf card. What the module lacks for it is added to the module, generic, with its test.

## Tests

`backend/tests/test_logic.py`: the groups and their nesting, a group of nothing, the trace, words, a check that goes too deep, a map. `app/frontend/tests/logic.test.mjs`: the same in the renderer, the form an editor holds, the drawing (leaves at the left in order, a group right of its items, the result at the right, every item joined), the row filter on it, the conditions said at once, a lookup's records in words and kept as written in the scenes of a plan, and that every word has its Japanese.
