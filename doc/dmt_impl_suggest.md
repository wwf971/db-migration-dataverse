<!-- Suggestions: what the tool tells from the names and types of tables and columns, proposed and never decided: the table of a target a source table corresponds to, the columns of two tables matched, the column a column corresponds to, the option sets some tables use. How names are compared, each suggestion, the apis, where the app uses them. Parent document: dmt_impl.md -->

# Suggestions: Design

Nobody pairs a thousand tables by hand, nor two hundred columns of each pair. **A suggestion is what the tool tells from names and types alone**: which table of the target a source table most likely corresponds to, which columns of two tables belong together. It reads nothing from a database and decides nothing: a form proposes it, with how likely it is and why, and a person keeps or changes it.

```text
source table ─┐
              ├─▶ suggestion (names, types, columns in common) ─▶ candidates, each { score 0..1, reasonList }
target tables ┘                                                    │
                                                                   ▼
                              a form: the likeliest taken as its first value, the others one click away
```

Each suggestion is a function of tables in the neutral form ([dmt_core_database.md](dmt_core_database.md#readings)), with nothing of a migration or of a migration check in it (`backend/dmt/suggest/`), declared once in `SUGGEST_LIST` so a tool lists what it can ask for (`suggest/list`):

| suggestion | given | answers | module |
| --- | --- | --- | --- |
| `table-match` | a source table, the tables of a target | the target tables it most likely corresponds to; for many source tables, one target each | `suggest_table.py` |
| `column-match` | a pair of tables | their columns matched one to one, but those left out | `suggest_column.py` |
| `column-rank` | a column of a source table, a target table | the columns of the target it most likely corresponds to | `suggest_column.py` |
| `choice-derive` | some tables | the option sets their columns use: local, global, or both | `suggest_choice.py` |

A new suggestion is a function there and a line of `SUGGEST_LIST`; whoever uses one gives it its tables and takes its answer.

## Names compared

Everything starts from two names of each thing, its logical name and its display name (`suggest_name.py`, `name_score`):

| the two things have | score | said as |
| --- | --- | --- |
| the same logical name | 1.00 | *the same logical name* |
| the same logical name **but for the prefix of the publisher** | 0.95 | *the same logical name but for its prefix* |
| the same display name | 0.90 | *the same display name* |
| names alike (letters in common in their order; a name holding the other whole) | up to 0.80 | *display names alike*, *logical names alike* |

- **The prefix** is what Dataverse puts before every custom name of a solution: two to eight letters and digits, then `_` (`new_member`, `cr1a2_member`: both are `member`). Two environments built by two publishers call the same table by two prefixes, which is why a name is compared without it (`name_core`). A system table has none (`account`).
- Names are compared in one form (`name_norm`): full and half width as one, without case, spaces or punctuation.
- Many names are never held one against another: a name is held against the few that share three-letter pieces with it (`NameIndex`), so a thousand source tables are paired with a thousand target tables in a moment.

## Tables

**A target table is likely the table of a source table by its names first, then by its columns** (`table_score`): the score of the names (65%) and the share of the columns of the smaller table found in the other by their name with a type that fits (35%). The columns every table has (who made a row and when, its owner, its state) say nothing and are left out. Numbers of columns far apart (one less than half the other) take a little away; a table of the same name stays likely whatever became of its columns; the table of an N:N relationship corresponds to one of them only. A table whose columns were never read is judged by its names.

- `table_rank(source, target tables)`: the candidates of one source table, the likeliest first.
- `table_pair(source tables, target tables)`: **one target for every source table, one to one**: the pairs are taken from the likeliest down, a target table once; a source table whose likeliest table is taken, or not likely enough (under 0.6), has no target, and its candidates are said for a person to choose.

## Columns

**The columns of two tables are matched by their names, then by their types** (`column_score`): the score of the names; the same type a little more, types that cannot carry each other's values much less; two lookups referring to tables of the same name a little more.

- `column_match(source table, target table, excludeList)`: **the columns matched one to one**. A pair is proposed from 0.7 up; an equal logical name is taken first, the rest from the likeliest pair down, a column once. It answers the pairs, the columns left out, and the columns of each side nothing was matched to. The primary id of each side is no column to match: it is what a row is found by.
- **The columns left out** are named by logical or display name. By default who made and changed a row, and when: `createdby`, `createdon`, `modifiedby`, `modifiedon` (作成者, 作成日, 更新者, 更新日), which differ on purpose after a migration. The list is the config key `check.columnMatchExcludeList` ([dmt_core_config.md](dmt_core_config.md#the-keys)); taking its value out of a layer gives the default back, and so does *Restore the default* wherever the list is edited.
- `column_rank(source column, target table)`: the columns of the target a column most likely corresponds to, the likeliest first; a column another column is held against already is said so.

## Option sets of tables

`choice_list_of_tables(tables, option sets, kind)`: **the option sets the columns of some tables use**, the local ones (of one column), the global ones (shared), or both. An option set a column names that was not read cannot be told local from global: it is said, never guessed. It is what an option set scope is derived from a table scope by, and what a plan (a migration plan, a migration check plan) takes as the option sets of concern of its tables of concern ([dmt_core_scope.md](dmt_core_scope.md#of-concern)).

## The apis

A suggestion is given the tables it works on as **a set of tables**: `{ plan, param }` (the tables of concern of a database parameter of a plan, a migration plan or a migration check plan: the plan's own tables over its database as read) or `{ database, tableScope?, choiceScope? }` (what was read of a database, narrowed by scopes).

| | |
| --- | --- |
| `suggest/list` | the suggestions, what each tells from, its options with their defaults; the columns left out as the workspace has them |
| `suggest/table/match { source, table, target, limit? }` | the candidates of one source table |
| `suggest/table/pair { source, target, tableList? }` | a target for every source table of a set |
| `suggest/column/match { source, sourceTable, target, targetTable, excludeList? }` | the columns of a pair of tables matched |
| `suggest/column/rank { source, sourceTable, column, target, targetTable, takenList? }` | the candidates of one column |
| `scope/derive` | an option set scope derived from a table scope ([dmt_core_scope.md](dmt_core_scope.md#imported-derived)) |

## In the app

| where | what is suggested |
| --- | --- |
| *Add actions* of a migration check plan, **the tables of concern, paired** | every source table of concern with its likeliest target table (`suggest/table/pair`): a list of pairs, each ticked or not, its target changed where it stands (the candidates first), how likely it is beside it with why under the pointer |
| *Add actions*, one pair of tables | the source table chosen, its likeliest target tables are proposed and the likeliest taken |
| *Add actions*, both | **the columns of each pair are matched** (ticked by default), each pair compared the way its types call for ([chk_impl_action.md](chk_impl_action.md#rules-proposed)); the columns left out are edited there, and kept for the next time |
| *New action…* of the scenes of a migration check plan | the table looked into: the likeliest tables of the table read from stand first, each saying how likely |
| a column rule (its form, the card of its line) | the columns of the target offered the likeliest first, each saying how likely; a way of comparing chosen takes the likeliest column when none of the same name is there |
| a table scope | *Derive an option set scope…* ([dmt_core_scope.md](dmt_core_scope.md#in-the-app)) |
| *Settings › Migration check* | the columns left out when columns are matched |

```text
app/frontend/src/suggest/
  suggest-data.js         what the pages compute of a suggestion: a likeliness as a percent and a color, the
                          pairs a person keeps, the columns offered the likeliest first (pure; tested)
  SuggestScore.jsx        how likely a pair is: a small chip, why under the pointer; "by hand" for a pair a person chose
  TablePairList.jsx       source tables each with its target: ticked, changed, searched; it knows nothing of what the pairs become
  ColumnExcludeField.jsx  the columns left out, as tags, with the button giving the default back
  use-column-rank.js      the candidates of a column, asked once per column while a form is open
```

A line of a column let go on the empty canvas of an action's scene opens a search of the columns of the target, the name of the source column typed first ([chk_impl_ui.md](chk_impl_ui.md#a-column-searched-where-a-line-is-let-go)): while that name stands, the likeliest columns come first, each saying how likely; typing searches by the names, as a person would.

## Tests

`backend/tests/test_scope.py` (`SuggestCase`, `ConcernCase`): names without their prefix, a table finding its likeliest tables by names and columns, tables paired one to one, columns matched by names and types with what is left out, the candidates of a column, rules proposed from the pairs. `app/frontend/tests/scope.test.mjs`: a likeliness in a percent and a color, the pairs as a person keeps them, the columns offered the likeliest first.
