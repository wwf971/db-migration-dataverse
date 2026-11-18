<!-- The tool Data check in the app: its landing page, the page of a plan (parameters, the scenes of its actions, the actions, the option set mappings, the problems), the dialogs of an action and of a column rule, the page of an execution (figures, batches as blocks, receipts), the report. Parent document: chk_impl.md -->

# Data check in the App: Design

**The tool Data check** is one of [the tools of the app](dmt_impl_ui.md#the-tools), with the root `/check`, and the only tool of the executable `DataCheck`. It is built from what the app already has: the path system, the side panel and the overview are drawn from its graph ([As resources](chk_impl.md#as-resources)) with no code of their own, its pages are the general components (`Page`, `Section`, `DataTable`, `FormDialog`, `DetailDialog`, `KeyValue`, `BlockMap`), and its diagrams are the scenes of a migration schema and the pipeline drawing of the ETL operators. As everywhere in the app, **a page shows structure and a form is a dialog**.

```text
app/frontend/src/
  view/Check.jsx             the route: which page a path of /check is
  view/CheckPlan.jsx         the plans; the page of a plan
  view/CheckPlanDialog.jsx   the dialogs of a plan: from a schema, a parameter, actions added, an action
                             (settings, filter, rules, trial), a column rule, an option set mapping, the options
  view/CheckExec.jsx         the executions; the page of an execution; the report; a receipt, a batch
  view/CheckReceipt.jsx      a receipt drawn: counts, the columns that differ, rows by outcome
  view/check-act.js          what makes a plan and an execution at once
  view/check-data.js         what the pages compute: labels and tones, a rule and a key in words, the
                             state of an execution, its batches as blocks (pure; tested)
  graph/check-plan-scenes.js the scenes of a plan, and what can be done in each (#the-scenes-of-a-plan)
  etl/                       the step editor, the filter editor, the pipeline drawing (dmt_impl_etl_ops.md#in-the-app)
  i18n-ja-check.js           its Japanese
```

| path | page |
| --- | --- |
| `/check` | the overview of the tool: the canvas of its resources, by what hangs together or by kind (`Overview` with the graph of the tool; the columns of the second view are the base resources, then plans, then executions) |
| `/check/plan`, `/check/exec` | the plans, the executions: tight lists, a row opening its resource |
| `/check/plan/{id}` | [the page of a plan](#the-page-of-a-plan) |
| `/check/exec/{id}` | [the page of an execution](#the-page-of-an-execution) |
| `/check/exec/{id}/report` | [the report](#the-report) |
| `/database/…`, `/connection/…`, `/pool/…`, `/api/…` | the base resources, the same pages as in the migration tool, shown in the tool the reader is in ([The tools](dmt_impl_ui.md#the-tools)) |

**Nothing is made through a form of names.** *New check plan* makes a plan at once, with its default name, and opens it; *From a migration schema…* asks only which schema; *Run* on a plan makes an execution, starts it and opens it. A name is changed on the page (`RenameButton`).

## The page of a plan

From top to bottom, what a plan is made of, each a section:

| section | what it shows | what opens |
| --- | --- | --- |
| the head | the name, whether it can run (*can run*, or the number of errors), *Add actions…*, *Run*, and under **⋯** its options and removing it | |
| **Parameters** | a card per parameter: its id as a chip, what it stands for (the database with what it is reached through and **its active reading: when it was read, how many tables and option sets**; a schema with what it gives) | *Change…*, *Add a parameter…*: the parameter dialog |
| **Actions** | a tight table: the action with its two tables, its kind, how rows are found, the rows checked, **how many columns are compared each way** as chips, where its rules are from, its problems | a row: the action dialog |
| **The plan in scenes** | [the scenes of the plan](#the-scenes-of-a-plan): the plan as a board, its actions in order, an action as its tables and column rules, an option set mapping; **everything the forms do is done there too** | a row, a label, a card: its scene, or what can be done with it, in place; a double-click or a right-click: what can be done; the pencil: edited in place |
| **Option set mappings** | the mappings of the plan's own | a row: the mapping dialog |
| **Problems** | what cannot be resolved, with where; nothing: said so | |
| **Executions** | the executions made from it, with their state and counts | a row: the execution |

The scenes come after the actions: the table says what each action is, the scenes how the plan hangs together and where to change it.

## The scenes of a plan

**The plan is drawn so that what its forms do is done where it is drawn, in the viewport, never in a form over it** (`graph/check-plan-scenes.js`, `checkPlanProviderBuild`): a viewport of the flexible switch of cloud-dev-vis, its scenes generated from the plan (`check/plan/get`), each saying what can be done in it. **Every segment of a path is a scene**, so the path bar reads *Example check › Actions › 2. 会員基本情報 → 会員情報*:

| path | the scene | a click |
| --- | --- | --- |
| `/plan` | **the plan as a block board** ([dmt_impl_ui.md](dmt_impl_ui.md#the-block-board)): *Parameters* (each with its id and what it is reached through), *Actions* (**numbered in the order they run**; *off* when switched off; red or amber with errors or warnings), *Option set mappings*, *Executions*; a line from a mapping to the actions going through it (the two database parameters every action uses are named on its row when there are more than two, not drawn). Its view **By table**: every table an action reads from at the left, every table it looks into at the right, a line per action labelled with its number and how many columns it compares | an action, a mapping: its scene; a parameter, a dashed row: what can be done with it, in the panel where it was clicked |
| `/plan/actions` | **the actions in the order they run**, one under another, an arrow from each to the next | an action: its scene |
| `/plan/actions/{id}` | **one action**: its two tables, **a line per column rule labelled with how the column is judged** (*same value*, *same record*, *same id and name*, *same name*, *same label*, *via 連絡方法*, the steps of a pipeline), colored by the way; the columns not compared a dashed bundle into the card **Not compared** under the source table; a constant from a card of its own under the target table; over them **the card of how it checks** (rows found by, rows checked, rows per batch, where its rules come from; its problems, red) | a label, the card: what can be done with that rule, with the action, in the panel |
| `/plan/mappings` | the option set mappings of the plan, each with its two option sets and how many options are paired | a mapping: its scene |
| `/plan/mappings/{key}` | one mapping: its two option sets (value and label of each option), a line per pair; *Imported* under them when it is a copy of a mapping of a migration schema | a card: what can be done with the mapping |

**Two ways of doing, both in the viewport:**

- **Commands** (`provider.commandListGet`, `@react-doc/package/cloud-dev-vis/doc/card-diagram-flexible-switch.md#commands`): **a double-click on the empty canvas, or the + of the bar, gives what is done in the scene; a right-click on a row, a card or a line, and a click on a label, a dashed row or the card of how an action checks, what is done with it** (a link `command:`). The panel is the one of a double-click in the visual editor of the framework; a command is done at once, or asks for what it needs state by state (a table, then another; a name typed; columns ticked). **What cannot be done there is shown greyed out with why** (`isDisabled`, `reason`), never hidden: *Actions from table maps…* and *Import an option set mapping…* while the plan is given no migration schema, *Run it earlier* for the first action, a lookup way for a column that is not a lookup on both sides.
- **Editing in place** (`scene.edit`, `@react-doc/.../card-diagram-flexible-switch.md#a-scene-edited-in-place`): the pencil of the bar, or *Edit in place*, makes the scene of an action or of a mapping the visual editor of the framework, its bar (undo, redo, Save, Cancel) over the canvas; Save writes the draft back and reads the plan again.

| scene | commands of the scene | commands of a thing | edited in place |
| --- | --- | --- | --- |
| `/plan` | **New action…** (the table read from, searched in the database parameters' tables; the table looked into, the same name first; row comparison or row count; then its scene), **Actions from table maps…** (tick the table maps), **Add a database parameter…**, **Add a migration schema parameter…**, **New option set mapping…** (two option sets, paired by value then label, then its scene), **Import an option set mapping…** (a mapping of a schema given to the plan; its own name or **an alias** typed; copied into the plan, `check/plan/choice/import`), *Options of the plan…* (one option, its value typed), *Run the plan* | an action (as below), a parameter (*Another database…* or *Another migration schema…*, *Reached through…*, *Open the database*, *Remove it…*), a mapping (as below), an execution (*Open*) | |
| `/plan/actions` | *New action…*, *Actions from table maps…* | an action | |
| `/plan/actions/{id}` | the commands of the action: *Edit in place*, *Rename…*, *Rows per batch…*, **Rows found by…** (the same id, or a key: the pairs of columns ticked), **Rows checked: a condition…** (a column, a condition of its type, a value typed: added to the conditions), *Every row*, **Run it earlier / first / later / last**, *Switch it off / on*, *Remove it…* (asks to be sure) | a column rule (its line or label): **the ways it can be compared**, at once (*same value*, *same record*, *same id and name*, *same name*, *same option value*, *same label*, *via* a mapping of the plan, *Not compared*), *Remove the rule*, *Edit in place*; rules taken from a table map are written into the action first | **its rules are the lines**: drawn from a column of the source to one of the target (or to *Not compared*), taken away to drop the rule; how a column is compared is a property of its row (*Compared*, in the edit card); a constant is a text operator joined to a column of the target, its value its description; the card of its settings: its name in the title, rows per batch typed |
| `/plan/mappings` | *New option set mapping…*, *Import an option set mapping…* | a mapping | |
| `/plan/mappings/{key}` | *Edit in place*, **Rename…** (*Give it an alias…* for an imported one), *A value without a pair…*, *Pair them again*, *Remove it…* | | **its pairs are the lines**: drawn from an option of the source to one of the target, taken away to unpair it; the card of its settings: its name (an alias) in the title, *a value without a pair* a menu in its cell |

**The commands are given what they do** (`act`: call the api, go to a page, go to a scene once the plan is read again), so the module knows no store and is tested as it is; nothing of the plan opens a form from the viewport (`linkOpen` answers only a page of the app, `go:`). A change reads the plan again and gives the viewport a new provider: it stays in the scene it shows, and a command that made something goes to it (`sceneGo`). The forms stay under the scenes, in the sections of the page: the filter of nested conditions and the steps of a pipeline are written there.

**An imported mapping is the plan's own copy** (`check/plan/choice/import { param, key, name }`): its option sets are those of the database parameters standing for the schema's two databases, its pairs and what a value without a pair does as the schema has them, under the name given (an alias) or the schema's; it remembers where it came from (`from: { param, key }`). A plan given no database parameter for a side of the schema cannot take it, and says so.

The viewport opens **as large as the window** with the button at the end of its bar ([dmt_impl_ui.md](dmt_impl_ui.md#the-diagrams)).

## The forms

Every form is a dialog (`FormDialog`, `DetailDialog`), registered in `checkPlanDialogs` / `checkExecDialogs` and opened with `store.dialogOpen`.

| dialog | what it asks |
| --- | --- |
| a parameter | its type; a database and **what it is reached through when the plan runs** (a connection of it, a pool of it, or the connection it is bound to); or a migration schema; its id in the plan (given when left empty). It says that the tables are those of the active reading |
| actions added | *the table maps of a migration schema* (those of a schema parameter as a check list, the ones a plan action already uses said so) or *a pair of tables* (the kind of check, a table of each database parameter): the rules are then proposed from the names |
| **an action** | large, in three parts: its settings (name, batch size, how a row finds its row, enabled or not, a note); **the rows checked** (the filter in words, *Filter…* opening the filter editor); **the column rules** as a table (source column, how it is compared as a chip, target column, the rule in words), a row opening the rule. Taken from a table map, the rules are read-only with *Write them into the action*; *A constant column* adds a rule starting from nothing. *Try it* runs the action on its first rows and shows the receipt in place |
| **a column rule** | how the column is judged the same, as a switch of five (*The same value*, *Through steps*, *Lookup*, *Option set*, *Not compared*); the target column; then what the way needs: the step editor with a value tried and **the pipeline drawn as it is edited** (a check meets in the middle; *Steps on the target value too*), the two choices of a lookup (the name beside the id standing under *the same id*), the three of an option set with the map chosen among those of the plan and of its schema parameters, the reason of a column not compared |
| how a row finds its row | inside the action's settings: *The same id*, or *Found by key* with its pairs of columns, each with steps on the source value |
| an option set mapping | a name, the two option sets (each chosen from a database parameter), every option of the first with the option of the second it is written as (*Pair by value, then label* proposes), and what a value without a pair does |
| the options | batch size, page size, batches at once, rows kept per outcome, tries |

A dialog of an action keeps one size while it is open; a rule is a second dialog over it. What a dialog saves is checked by the backend, and what it refuses is said in the dialog.

## The page of an execution

| part | what it shows |
| --- | --- |
| the head | its state as a chip and in a sentence; *Run* (*Resume* when it is paused), *Pause*, the report exported (JSON, YAML), its folder, and under **⋯** removing it |
| the figures | actions done of all (and how many clean), batches done of all with a bar, rows checked, and **the five outcomes each in its tone** (same green, different amber, missing red, ambiguous violet, not judged red; a zero grey) |
| **What it runs** | the plan it froze and each database parameter with what it is reached through, as links; when it was frozen and with which options |
| **Batches** | a [block map](dmt_impl_ui.md#block-maps): **a row per action, a block per batch in its state** (waiting, going, done with every row the same, done with rows that are not, failed), counted in the legend. A block opens its batch: its range of ids, its counts, its rows that are not the same |
| **Actions** | a table: the action, its state, batches done, and the counts by outcome as columns of numbers. A row opens its receipt |
| **Report** | once complete, the link of its report; before, that it is written when every action is done |
| **Runs** | every run: when it started and ended, how it ended (every action done, paused, a batch failed, crashed), its requests, its error |

While a run goes the page reads again every second; when it ends, everything is read once more (the graph and the lists: its report is there). The states of the batches are `BATCH_STATE_LIST` and `checkBlockMap` of `check-data.js`, given to the general `BlockMap`.

**A receipt** (`ReceiptView`, in a `DetailDialog`): what was asked (the kind, the two tables, how rows are found, the rows checked), the result with the batches done, the counts as figures, the columns that differ with how often, and **the rows by outcome**: a figure is a button choosing its outcome, the table under it listing those rows (the id, the row of the target, and for a different row each column with the two values, with what they became through their steps when there are steps). The first rows come with the receipt; the rest is read by page.

## The report

The page of the item under a complete execution (and, before that, of what it found so far, said so): the same figures, **what it was made on** (the execution, the plan, when it ran and when the report was written, each database with what it was reached through and which reading its tables are of, the batches), and the receipt of every action as the table of the execution page. *Export as JSON*, *Export as YAML* write the file into the workspace and hand it to the browser to save.

## Look

- The kinds have their own marks (`resource.js`): the tool a shield and a plan a list to do, teal; an execution a check mark and a report a checked file, green.
- The ways of comparing are small outlined chips of one tone each (`COMPARE_COLOR`), the same on the plan page, in the action dialog and in the scenes' notes; the outcomes have one tone each everywhere (`OUTCOME_COLOR`, `OUTCOME_TONE` for blocks).
- A time is shown with its zone (`timeShort`); a path and a logical name are never monospace.
- Every text goes through `t()`; the Japanese of the tool is `i18n-ja-check.js`, merged into `i18n-ja.js`. Words the migration tool already has keep its Japanese; where a word means something else here it is another English text (*Check action*, *Run time*), never a second meaning of one key.

## Tests and checking

`app/frontend/tests/check.test.mjs`: the operators as the renderer reads them, a rule and a key in words, the counts, the state of a batch and of an execution, the blocks of the batches, **the scenes of a plan** (the board with its numbered actions and the line from a mapping, the view by table, the actions in order, an action with its labelled rules, its Not compared and its constant, a mapping), **their commands** (scene by scene, greyed out with why, the order changed, a removal asked first, a new action asked state by state, a mapping renamed by a text typed, no form opened) and **what is edited in place** (a mapping: its alias, a value without a pair, pairs drawn either way, an option paired twice refused; an action: a rule per line, the way of a row, a constant, its batch), the tool a path is shown in, and that every label of the tool has its Japanese. The pages are looked at with Playwright against `dmt serve` on the example, light and dark, English and Japanese, as [dmt_impl_ui.md](dmt_impl_ui.md#look) says; `?target=data-check` shows the executable holding this tool alone.
