<!-- The tool Data check in the app: its landing page, the page of a plan (parameters with what is of concern of each, the actions, the scopes of the plan, the scenes of the plan and how an action and a mapping are edited where they are drawn, the option set mappings, the problems), the two basic things of an action after its tables (how its rows are found, which rows are checked: a label each in its scene, the key drawn as lines, a tile and a form each in its dialog), the dialogs of a parameter, of actions added from pairs of tables, of an action and of a column rule, the page of an execution (figures, batches as blocks, receipts), the report. Parent document: chk_impl.md -->

# Data check in the App: Design

**The tool Data check** is one of [the tools of the app](dmt_impl_ui.md#the-tools), with the root `/check`, and the only tool of the executable `DataCheck`. It is built from what the app already has: the path system, the side panel and the overview are drawn from its graph ([As resources](chk_impl.md#as-resources)) with no code of their own, its pages are the general components (`Page`, `Section`, `DataTable`, `FormDialog`, `DetailDialog`, `KeyValue`, `BlockMap`), and its diagrams are the scenes of a migration schema and the pipeline drawing of the ETL operators. As everywhere in the app, **a page shows structure and a form is a dialog**.

```text
app/frontend/src/
  view/Check.jsx             the route: which page a path of /check is
  view/CheckPlan.jsx         the plans; the page of a plan
  view/CheckPlanDialog.jsx   the dialogs of a plan: from a schema, a parameter, actions added, an action
                             (its four basic things, settings, rules, trial), how its rows are found, which
                             rows are checked, a column rule, an option set mapping, the options
  view/CheckExec.jsx         the executions; the page of an execution; the report; a receipt, a batch
  view/CheckReceipt.jsx      a receipt drawn: counts, the columns that differ, rows by outcome
  view/check-act.js          what makes a plan and an execution at once
  view/check-data.js         what the pages compute: labels and tones, a rule and a key in words, an action
                             found among many, the state of an execution, its batches as blocks (pure; tested)
  graph/check-plan-scenes.js the scenes of a plan, and the commands of each (#the-scenes-of-a-plan)
  graph/check-plan-scene-edit.js   an action and a mapping as drafts: what follows from a change, a
                             draft read back as what the plan keeps (#edited-where-it-is-drawn; pure)
  etl/                       the step editor, the filter editor, the pipeline drawing (dmt_impl_etl_ops.md#in-the-app)
  scope/                     the scopes of a plan and the field naming one (dmt_core_scope.md#in-the-app)
  suggest/                   the pairs of tables suggested, how likely, the columns left out (dmt_impl_suggest.md#in-the-app)
  i18n-ja-check.js           its Japanese
```

| path | page |
| --- | --- |
| `/check` | the overview of the tool: the canvas of its resources, by what hangs together or by kind (`Overview` with the graph of the tool; the columns of the second view are the base resources, then plans, then executions) |
| `/check/plan`, `/check/exec` | the plans, the executions: tight lists, a row opening its resource |
| `/check/plan/{id}` | [the page of a plan](#the-page-of-a-plan) |
| `/check/exec/{id}` | [the page of an execution](#the-page-of-an-execution) |
| `/check/exec/{id}/report` | [the report](#the-report) |
| `/check/plan/{id}/scope/{scope}` | a scope of the plan's own: the page of a scope ([dmt_core_scope.md](dmt_core_scope.md#in-the-app)) |
| `/database/…`, `/connection/…`, `/pool/…`, `/api/…` | the base resources, the same pages as in the migration tool, shown in the tool the reader is in ([The tools](dmt_impl_ui.md#the-tools)) |

**Nothing is made through a form of names.** *New check plan* makes a plan at once, with its default name, and opens it; *From a migration schema…* asks only which schema; *Run* on a plan makes an execution, starts it and opens it. A name is changed on the page (`RenameButton`).

## The page of a plan

From top to bottom, what a plan is made of, each a section:

| section | what it shows | what opens |
| --- | --- | --- |
| the head | the name, whether it can run (*can run*, or the number of errors), *Add actions…*, *Run*, and under **⋯** its options and removing it | |
| **Parameters** | a card per parameter: its id as a chip, what it stands for (the database with what it is reached through, **its active reading: when it was read, how many tables and option sets**, and **what of it is of concern**: how many tables and option sets of how many, with the scope saying so as it is named, *Facility:{Masters,Ledgers}*, opening it; a schema with what it gives) | *Change…*, *Add a parameter…*: the parameter dialog |
| **Actions** | a tight table **under a search** (a name, a table of either side by the name people read or its logical name, a parameter, the kind: `actionListFind`; how many of how many beside it, the order they run in kept): the action with its two tables, its kind, how rows are found, the rows checked, **how many columns are compared each way** as chips (wrapping in the cell, three a line when the table lays itself out), where its rules are from (the mark and the name of the schema on one line, the table map named only when it is of another table than the source, the whole sentence its tooltip; or *written in the action*), its problems. **A round mark at the start of a row chooses the action** (once more: none), and **Remove…** beside the search removes the one chosen, asking first (`check-plan-action-remove`, the question its own dialog asks): many are cleared without opening each | a row: the action dialog; its mark: chooses it |
| **Scopes of the plan** | the scopes kept with the plan (`ScopeSection`: [dmt_core_scope.md](dmt_core_scope.md#in-the-app)), held against the database of one of its parameters, chosen there | a row: the page of the scope; the buttons making one, importing one of a database |
| **The plan in scenes** | [the scenes of the plan](#the-scenes-of-a-plan): the plan as a board, its actions in order, an action as its tables and how each column is compared, an option set mapping; **an action and a mapping are changed where they are drawn** | a row of the board: its scene; a cell, a row, a line, the label *Settings*, the title of an action or a mapping: its edit, there; the labels *Rows found by* and *Rows checked* of an action: their form; the **+** of the bar, a right-click: what makes, orders or removes |
| **Option set mappings** | the mappings of the plan's own | a row: the mapping dialog |
| **Problems** | what cannot be resolved, with where; nothing: said so | |
| **Executions** | the executions made from it, with their state and counts | a row: the execution |

The scenes come after the actions: the table says what each action is, the scenes how the plan hangs together and where to change it.

## The scenes of a plan

**The plan is drawn so that it is read, and changed, where it is drawn** (`graph/check-plan-scenes.js`, `checkPlanProviderBuild`): a viewport of the flexible switch of cloud-dev-vis, its scenes generated from the plan (`check/plan/get`). **Every segment of a path is a scene**, so the path bar reads *Example check › Actions › 2. 会員基本情報 → 会員情報*:

| path | the scene | a click |
| --- | --- | --- |
| `/plan` | **the plan as a block board** ([dmt_impl_ui.md](dmt_impl_ui.md#the-block-board)): *Parameters* (each with its id and what it is reached through), *Actions* (**numbered in the order they run**; *off* when switched off; red or amber with errors or warnings), *Option set mappings*, *Executions*; a line from a mapping to the actions going through it (the two database parameters every action uses are named on its row when there are more than two, not drawn). Its view **By table**: every table an action reads from at the left, every table it looks into at the right, a line per action labelled with its number and how many columns it compares | an action, a mapping: its scene; a dashed row (*New action*): that command, asking for its first table |
| `/plan/actions` | **the actions in the order they run**, one under another, an arrow from each to the next | an action: its scene |
| `/plan/actions/{id}` | **one action**: its title (its name), the label **Settings** and beside it **a label for each of its two basic things**, *Rows found by* and *Rows checked* ([below](#rows-found-by-rows-checked)), and its two tables. **Each column of the source says how it is compared** in a column of the card, *Compared as*, in the color of the way (*same value*, *same record*, *same id and name*, *same name*, *same option value*, *same label*, *via 連絡方法*, the steps of a pipeline in words, *Not compared*, nothing for a column without a rule); **a line from a column compared to the column of the target it is held against**, in the same color; a constant a card of its own joined to its column; **how a row finds its row as lines in a look of their own** ([below](#rows-found-by-rows-checked)). **Every line says how in its label** (its rule in a few words, `compareShortOf`; a constant's *constant*), and **every handle is drawn while reading too**, filled where a line ends, so where a line may be drawn from is seen before editing. **Two views** (`viewList`): *Compared*, where a column not compared has no line, and *And what is not*, where it has a line to **a card 廃棄 of its own**, labelled with why (dashed) — [what is not compared](#what-is-not-compared). **The labels stand in one column beside the source table**, one per row, as one more column of it (`labelBand: true` of the lane router, `sceneRouteApply`: each label a distance along its line, no lane in the band); those of the constants beside the target. The gap between the tables is as wide as those bands and the lanes after them (`labelBandOf`, `diagramLaneWidthOf`) | anything of it: [its edit](#edited-where-it-is-drawn), there; the label of a line: its line, with [its card](#the-card-of-a-line); the label *Rows found by* or *Rows checked*: its form |
| `/plan/mappings` | the option set mappings of the plan, each with its two option sets and how many options are paired | a mapping: its scene |
| `/plan/mappings/{key}` | one mapping: its title (its name), the label **Settings**, its two option sets (value and label of each option); **each option of the source says what it is written as** in a column of the card, *Paired with*; a line per pair | anything of it: its edit, there |

**A click never opens a menu.** A click on a thing goes to its scene, changes it where it is, or, for what is no value of a draft (how the rows of an action are found, which are checked), opens its form; what can be *done* with a thing is a right-click ([Commands](#commands)).

### Rows found by, rows checked

**After its two tables, an action has two basic things: how a row of the source finds its row, and which rows are checked.** Each has **a label of its own beside *Settings***, saying its value in a few words (`actionLabelListBuild`):

| label | says | its color |
| --- | --- | --- |
| **Rows found by** (a row comparison) | *the same id*, or *key* with its columns (a pair said once where both sides name it alike: *key new_name, new_code*) | amber, as the lines drawing it |
| **Rows checked** | *every row*, or the conditions in words | blue once a condition narrows the rows, grey for every row |
| **Rows of the source counted**, **Rows of the target counted** (a row count) | the same, for each side | the same |

- The labels stand one after another over the tables (`labelsPlace`: each after the width the one before takes, estimated from its words, since a label is as wide as its words). A value too long for a label is cut with *…*; its form says the whole.
- **How a row finds its row is drawn as lines too**, in a look no rule has (`IDENTIFY_LINE_STYLE`: amber, heavier, dash-dot), ids starting with `identify:` (`lineIsIdentify`):

  | found by | the lines |
  | --- | --- |
  | the same id | **from the id of the source table (its row PK) to the id of the target table** |
  | a key of one column | from that column to the column it is looked for in |
  | a key of several columns | **from each column of the source into the operator AND, and from AND to each column of the target**: they find the row together. AND is a label under the target table, where a constant stands and for the same reason ([What is not compared](#what-is-not-compared): never in the gap) |

- A line of the key leaves **a handle of its own** on its row (`k-{column}`, no square drawn: nothing is drawn from it), at the middle of the row, or a little above the handle of the rule when that column is compared too. It says *the same id* or *by key* where its row has no line of a rule beside it; beside one, the look alone says it, so the labels of the band stay one per row. A column of the key a table no longer has is not drawn (the problem of the action says it).
- **They are not changed in the draft of the scene**, for now: read there, changed in their form. `actionLinesDecorate` leaves their look, `lineColumnOf` reads them as no rule, and `actionDraftReact` **puts them back** when one is taken away or moved; a line of a rule let go on a handle of the key is meant for that row, so it ends at the handle of its column; one drawn to AND is taken away. `actionDraftRead` reads the rules as if they were not there.
- **A click on such a label opens its form** ([The forms](#the-forms)), alone over the page: the label is a link starting the command of its form (`link: command:identify-form`, `command:filter-form`, `command:filter-target-form`; `LABEL_FORM`), which a draft of the scene never holds. **A right-click on it** (for *Rows found by* also on AND or on a line of the key) gives what changes that thing ([Commands](#commands)).

### Edited where it is drawn

**An action and a mapping are changed in their scene, as a doc page's diagram is in its visual editor** (`@react-doc/package/cloud-dev-vis/doc/card-diagram-flexible-switch.md#a-scene-edited-in-place`): the diagram of the scene is itself the draft, so **a click on the thing to change starts the edit there, with nothing moving**: no mode is entered first, the tables stand where they stood, the camera is the same. The bar of the editor (what is edited, unsaved or not, undo, redo, **Save**, **Cancel**) floats over the top of the canvas; an edit that changed nothing ends by itself (Escape, a click on the empty canvas, going to another scene).

| a click on | what is changed, where |
| --- | --- |
| the cell *Compared as* of a column | **how the column is compared**: a menu in the cell, of the ways its kind can take (a lookup: by record, by id and name, by name; an option set: by value, by label, through a mapping of the plan). Choosing a way draws its line to the column of the same name (refused, with why, when the target has none: draw the line); *Not compared* takes the line away |
| a handle of a row, dragged to a row of the other table | **the column it is held against**: a line drawn; from a column not compared, it is compared the way its types call for (a lookup on both sides: the same record). A line picked up where it leaves and dropped on another column has that new target; let go off every handle, it is taken away and the rule dropped |
| a row of the source (its name, not its cell) | the edit card beside the table: how it is compared, **why it is not compared**, a note |
| the cell *Paired with* of an option | **what the option is written as**: a menu of the options of the target (*No pair*); its line follows, and a line drawn or taken away is followed by the cell |
| the label **Settings** | **the edit card to its right**: of an action, its name, whether it runs with the plan, rows per batch (empty: as the plan says), a note, and, only said, what it checks, where its rules come from, its problems (the label carries a red or amber dot); of a mapping, its name, what a value without a pair does, and its two option sets |
| the title of the scene | **the name, typed where it stands** (the name of the settings follows, and the other way round); for an imported mapping, its alias |
| the words of a constant's card | its value |
| a line, its label | **[the card of the line](#the-card-of-a-line)**: how its column is compared, as in the form of the action; a constant's line: the two columns it joins, and *Remove line* |
| a handle of a column, dragged and let go on the empty canvas | **[the columns of the target searched there](#a-column-searched-where-a-line-is-let-go)**, the name of the column typed first |
| a handle of a column, dragged to a 廃棄 (view *And what is not*) | the column **not compared**: its line ends at a 廃棄 of its own |

- **The structure is given** (`isStructureFixed`): the tables are those of the databases, their rows their columns. Nothing is added, moved or removed there, no toolbar of a row is drawn, and a value that is not the plan's to say (a logical name, a type) reads as it does while reading.
- **A cell and its line say the same thing twice, so each follows the other** (`actionDraftReact`, `mappingDraftReact`: `edit.react` of the scene), as one step of the history: an undo takes both back.
- **Save writes the draft back** (`actionDraftRead`, `mappingDraftRead`) and reads the plan again: `check/plan/action/set`, `check/plan/choice/set`. Rules taken from a table map are written into the action first, **only when one of them was changed** (`actionDraftRuleSignature`): renaming an action leaves its rules the map's. What is not the draft's to say of an action is kept (how rows are found, which rows are checked, the steps of a pipeline, rules of columns the tables no longer have). What the backend refuses is said in the bar, and the draft stays.
- What needs more than a cell stays a form: the filter of nested conditions, a key of several columns with their steps, each opened by its label in the scene ([Rows found by, rows checked](#rows-found-by-rows-checked)) or by its tile in the form of the action (a row of *Actions*). The steps of a pipeline are set in the card of its line too.

#### The card of a line

**A line of a column says how that column is compared, and a click on it (or on its label) opens the same fields as the form of the action** (`RuleFields` of `view/CheckPlanDialog.jsx`, drawn in the edit card of the framework by `lineCardGet`: `view/CheckRuleCard.jsx`): the way (*The same value*, *Through steps*, *Lookup*, *Option set*, *Not compared*), the column of the target, the steps of a pipeline, the way a lookup or an option set is compared (a map of the plan, of a schema, or its own pairs), why it is not compared, a note; and **Take the line away**. A click on a label while reading starts the edit on that line, its card open.

- **What is set goes into the draft as the rule the line holds** (`data.rule`, `connectionDataSet` of the framework), and **the cell follows it** (`actionDraftReact`): its way (a pipeline or a map of its own: *as written*), why, its note; the label says it. A column of the target chosen moves the end of the line. Text typed is one step of the history while it is typed.
- **Save reads the rule of each line back as it was set** (`actionDraftRead`, `ruleOfLine`): the steps and the map with it, not the plain rule of its way. A rule a line holds that its cell no longer says (the cell changed afterwards) is dropped.
- **Not compared** in the view *Compared* takes the line away (the card says so first); in *And what is not* it moves the line to a 廃棄 of its own, where the reason is typed.
- A way chosen while the target has no column of the same name is held in the card until a column of the target is chosen, then the line is drawn to it.
- The menus of its fields stand over the card (the card stands at z-index 1500 over the page; a theme of its own raises `zIndex.modal` and its CSS variable).

#### What is not compared

**A column not compared can be drawn two ways, each a view of the scene with an edit of its own**: no line (*Compared*), or a line ending at **廃棄** (*And what is not*). In the second, **each such column ends at a 廃棄 of its own**, stacked under the target table and its constants in the order of the columns (`abandonStackOf`), so each line has a stretch of its own for its label (why it is not compared, or *not compared*); under them stands **Abandon a column** (列を廃棄), the one to draw a line to. A line dropped on any 廃棄 is the column not compared, and moved to the 廃棄 of its column; a 廃棄 whose line is taken away or moved to the target goes, and the others close up. 廃棄 stands under the target table, never in the gap: the lane router reads cards whose widths overlap as a column, so a card in the gap made every line cross a column of its own.

#### A column searched where a line is let go

**A line from a column of the source let go on the empty canvas opens a search of the columns of the target** (`connectEmpty` of the edit, the hidden create action `column-pick`: `columnPickOf`): the panel of a double-click of the framework at that place, the **name of the column typed first and selected** (typing replaces it), every column listed by its name, with its logical name and type under it; **a word typed is searched in both the name and the logical name** (`columnSearch`: every word, the one equal to what is typed first, then those starting with it), **the matched part marked** in both. **While the name typed first stands, the columns the tool takes as the likeliest come first, each saying how likely** (`suggest/column/rank`, [dmt_impl_suggest.md](dmt_impl_suggest.md#columns)), whether they hold those words or not: a column renamed in the target is one click away. Choosing a column draws the line to it, or moves the line the column already has (a column has one line).

### Commands

**What makes, orders or removes something is a command** (`checkPlanCommandListGet`, `provider.commandListGet`: `@react-doc/.../card-diagram-flexible-switch.md#commands`): **the + of the bar, or a double-click on the empty canvas, gives what is done in the scene; a right-click on a row, a card or a line, what is done with it**. The panel is the one of a double-click in the visual editor of the framework; a command is done at once, or asks for what it needs state by state (a table, then another; columns ticked; a value typed). **What cannot be done there is shown greyed out with why** (`isDisabled`, `reason`), never hidden. **A value is no command**: nothing renames, chooses a way of comparing or pairs an option from a menu; that is done where it is drawn.

| scene | commands of the scene | commands of a thing |
| --- | --- | --- |
| `/plan` | **New action…** (the table read from, searched in the tables of concern of the database parameters; the table looked into, the likeliest tables first, each saying how likely; row comparison or row count; then its scene), **Actions from table maps…** (tick the table maps), **Add a database parameter…**, **Add a migration schema parameter…**, **New option set mapping…** (two option sets, paired by value then label, then its scene), **Import an option set mapping…** (a mapping of a schema given to the plan; its own name or **an alias** typed; copied into the plan, `check/plan/choice/import`), *Options of the plan…*, *Run the plan*, and **Find an action…** | an action (as below, with *Open*), a parameter (*Another database…* or *Another migration schema…*, *Reached through…*, *Open the database*, *Remove it…*), a mapping (as below, with *Open*), an execution (*Open*) |
| `/plan/actions` | **Find an action…**, *New action…*, *Actions from table maps…* | an action |
| `/plan/actions/{id}` | **Rows found by…** (the same id, or a key: the pairs of columns ticked), **Rows checked: a condition…** (a column, a condition of its type, a value typed: added to the conditions), *Every row*, **Run it earlier / first / later / last**, **A constant for a column…** (a column of the target, then its value), *Switch it off / on*, *Remove it…* (asks to be sure), *Find an action…* | the line of a rule: *Remove the rule*; a constant (its card, its line): *Remove the constant*; **the label *Rows found by*, the operator AND, a line of the key**: *Its form…*, *the same id* (greyed out when it is so already), *a key of columns…*; **the label *Rows checked*** (of a row count, of each side): *Its form…*, *Add a condition…*, *Every row* |
| `/plan/mappings` | *New option set mapping…*, *Import an option set mapping…* | a mapping |
| `/plan/mappings/{key}` | *Pair them again*, *Remove it…* | |

**Find an action…** is how one pair of tables is reached among hundreds: the panel lists the actions in the order they run and leaves those holding every word typed in their name, their tables (the name people read or the logical name), their parameters or their kind (`actionListFind`, the search of the list *Actions* of the page); choosing one goes to its scene.

**The scenes are given what they do** (`act`: call the api, go to a page, read the plan again, go to a scene once it is read, open a dialog), so the modules know no store and are tested as they are. A link of the viewport is a scene or a page of the app (`linkOpen` answers `go:`); the only forms opened from it are those of the two basic things of an action, by the commands *Its form…* (`act.dialogOpen('check-plan-action', { isIdentify | filterKey })`).

**A change is seen as soon as the plan is read again, and the plan is read first** (`act.reload`): the page asks for `check/plan/get` alone, gives the viewport its new provider (it stays in the scene it shows; a command that made something goes to it, `sceneGo`), and only then lets the rest of the app (the side panel, the lists) read itself again, without waiting for it. Reading everything first is what made a change slow to show ([dmt_impl_project.md](dmt_impl_project.md#the-workspace-object): what a call costs).

**An imported mapping is the plan's own copy** (`check/plan/choice/import { param, key, name }`): its option sets are those of the database parameters standing for the schema's two databases, its pairs and what a value without a pair does as the schema has them, under the name given (an alias) or the schema's; it remembers where it came from (`from: { param, key }`). A plan given no database parameter for a side of the schema cannot take it, and says so.

The viewport opens **as large as the window** with the button at the end of its bar ([dmt_impl_ui.md](dmt_impl_ui.md#the-diagrams)).

## The forms

Every form is a dialog (`FormDialog`, `DetailDialog`), registered in `checkPlanDialogs` / `checkExecDialogs` and opened with `store.dialogOpen`.

| dialog | what it asks |
| --- | --- |
| a parameter | its type; a database and **what it is reached through when the plan runs** (a connection of it, a pool of it, or the connection it is bound to), then **its tables of concern and its option sets of concern**: each a scope of the database or of the plan with, beside it, the groups of it (`ScopeRefField`; none: everything read; for option sets also those the tables of concern use); or a migration schema; its id in the plan (given when left empty) |
| actions added | where the pairs of tables come from, as a switch of three: *the table maps of a migration schema* (those of a schema parameter as a check list, the ones a plan action already uses said so); **the tables of concern, paired** (the kind of check, the two database parameters, then every source table of concern with the target table it most likely corresponds to: a list of pairs ticked or not, a target changed where it stands, how likely each is, the tables an action checks already said so); *one pair of tables* (the likeliest target tables of the source chosen are proposed). For pairs, **the columns of each pair are matched** unless unticked, with the columns left out edited there and the button giving the default back ([dmt_impl_suggest.md](dmt_impl_suggest.md#in-the-app)) |
| **an action** | large, in three parts: **its four basic things as tiles alike** (`ActionBasics`, of the general `FactTile`: two beside two, the same frame, the same height): *Source table* and *Target table* (the name people read, the parameter and the logical name under it), then ***Rows found by*** and ***Rows checked***, each **a button opening its form** (the whole tile, a pencil at its right; a row count shows the rows counted on each side instead); its settings (batch size, enabled or not, a note, its label standing on the border of its field), saved together; **its name is changed, and the action removed, from beside its title** (`titleAction` of the dialog: a pencil opening a small form, the default name, of its two tables, said; a bin asking first); **the column rules** as a table (source column, how it is compared as a chip, target column, the rule in words), a row opening the rule. Taken from a table map, the rules are read-only with *Write them into the action*; *A constant column* adds a rule starting from nothing. *Try it* runs the action on its first rows and shows the receipt in place |
| **a column rule** | how the column is judged the same, as a switch of five (*The same value*, *Through steps*, *Lookup*, *Option set*, *Not compared*); the target column, **the likeliest columns offered first, each saying how likely**; then what the way needs: the step editor with a value tried and **the pipeline drawn as it is edited** (a check meets in the middle; *Steps on the target value too*), the two choices of a lookup (the name beside the id standing under *the same id*), the three of an option set with the map chosen among those of the plan and of its schema parameters, the reason of a column not compared |
| **how a row finds its row** (*Rows found by*) | a form of its own (`IdentifyDialog`), opened from its tile or from its label in the scene: *The same id*, or *Found by key* with its pairs of columns, each with steps on the source value; a key lacking a column cannot be saved, and says so. Taken from a table map, it starts from what the map says and is written into the action when saved (said first) |
| **which rows are checked** (*Rows checked*; of a row count, the rows counted on each side) | a form of its own (`FilterDialog`), opened the same two ways: the filter editor of nested conditions, and what they read as |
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
- **Amber is how rows are found** wherever it is drawn: the label *Rows found by*, the lines of the key and AND in a scene, the mark of its tile in the form.
- The ways of comparing are small outlined chips of one tone each (`COMPARE_COLOR`), the same on the plan page, in the action dialog and in the scenes' notes; the outcomes have one tone each everywhere (`OUTCOME_COLOR`, `OUTCOME_TONE` for blocks).
- A time is shown with its zone (`timeShort`); a path and a logical name are never monospace.
- Every text goes through `t()`; the Japanese of the tool is `i18n-ja-check.js`, merged into `i18n-ja.js`. Words the migration tool already has keep its Japanese; where a word means something else here it is another English text (*Check action*, *Run time*; *Rows checked* of a plan, the rows it will check, against *Checked rows* of an execution, those it did), never a second meaning of one key.

## Tests and checking

`app/frontend/tests/check.test.mjs`: the operators as the renderer reads them, a rule and a key in words, the counts, the state of a batch and of an execution, the blocks of the batches, **the scenes of a plan** (the board with its numbered actions and the line from a mapping, no link opening a menu, the view by table, the actions in order, an action with the way of each column in its row, a line per column compared and its constant, the label of its settings, a mapping), **the two basic things of an action** (a label each beside the settings, placed one after another; the line from id to id, a key of one column, a key of several through AND under the target table; their handles; nothing of them a value of the draft; a row count with a label per side), **their commands** (scene by scene, greyed out with why, the order changed, a removal asked first, a new action and a constant asked state by state, none for a value; a click on a label opening its form, a right-click on it or on a line of the key changing that thing; an action found by its name or its tables) and **what is edited where it is drawn** (an action: a cell and its line following each other, a way refused where the target has no column, the name typed in the title, the draft read back rule by rule, the rules of a table map kept while none is changed, the label of every line, the view of 廃棄 with a 廃棄 per column and a line dropped on another's moved to its own, the rule set in the card of a line read back as set, a line let go searching the target and a column with a line having it moved, a line of the key put back when taken away or moved and a line let go on its handle moved to the handle of its column; a mapping: its cell and its line, its name, a value without a pair), the tool a path is shown in, and that every label of the tool has its Japanese. The pages are looked at with Playwright against `dmt serve` on the example, light and dark, English and Japanese, as [dmt_impl_ui.md](dmt_impl_ui.md#look) says; `?target=data-check` shows the executable holding this tool alone.
