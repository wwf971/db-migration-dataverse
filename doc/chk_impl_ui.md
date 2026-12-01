<!-- The tool Migration check in the app: its landing page, the plans as documents (icons or a list), a plan as a document kept in versions (the line saying which is read, saving, the versions, a plan read whole as a document or as its scenes, read only), what a plan depends on and what is not found as expected (with what can be done), the page of a plan (parameters with what is of concern of each, the actions, the scopes of the plan, the scenes of the plan and how an action and a mapping are edited where they are drawn, the option set mappings, the problems), the two basic things of an action after its tables (how its rows are found, which rows are checked: a label each in its scene, the key drawn as lines, a tile and a form each in its dialog), the dialogs of a parameter, of actions added from pairs of tables, of an action and of a column rule, the page of an execution (figures, batches as blocks, receipts, the errors, runs and log of what its runs did), the report (of an execution here, or read from a file, with the plan and the execution as it was its file holds), a report written as a file (a questionnaire). Parent document: chk_impl.md -->

# Migration check in the App: Design

**The tool Migration check** (the post-migration check: [chk_impl.md](chk_impl.md)) is one of [the tools of the app](dmt_impl_ui.md#the-tools), with the root `/check`, and the only tool of the executable `MigrationCheck`. It is built from what the app already has: the path system, the side panel and the overview are drawn from its graph ([As resources](chk_impl.md#as-resources)) with no code of their own, its pages are the general components (`Page`, `Section`, `DataTable`, `FormDialog`, `DetailDialog`, `KeyValue`, `BlockMap`), and its diagrams are scenes of the card diagram framework (its tables drawn by the cards of the migration model of cloud-dev-vis, as the table maps of a migration plan are) and the pipeline drawing of the ETL operators. As everywhere in the app, **a page shows structure and a form is a dialog**.

```text
app/frontend/src/
  view/Check.jsx             the route: which page a path of /check is
  view/CheckPlan.jsx         the plans; the page of a plan
  view/plan-kind.js          what differs between the two kinds of plan (a migration check plan, a migration
                             plan) for the views they share, each given the kind it shows: the three below
  view/CheckPlanVersion.jsx  a plan as a document in versions: the line under its title, saving, the versions,
                             Run with changes not saved, a plan read whole (a version, a frozen plan)
  view/CheckPlanDocument.jsx a plan drawn as a document, read only (DocumentSheet)
  view/CheckPlanDepend.jsx   what a plan depends on: what is not found as expected, localized, pointed elsewhere
  view/CheckPlanTable.jsx    the tables of a plan's own: their section, their page, a table added (a
                             questionnaire), a column, the actions moved to a version, where it is assumed to be
  view/CheckPlanDialog.jsx   the dialogs of a plan: from a migration plan, a parameter, actions added, an action
                             (its four basic things, settings, rules, trial), how its rows are found, which
                             rows are checked, a column rule, an option set mapping, the options
  view/CheckExec.jsx         the executions; the page of an execution (its body, ExecBody, also the execution as
                             it was that a report file holds); a receipt, a batch (of either)
  view/CheckReport.jsx       the report of an execution; the reports read from files, one of them, the execution
                             as it was; a report written as a file (ReportExportDialog, a questionnaire, given
                             kind check | mig: the migration execution report is written by it too)
  view/CheckRunLog.jsx       what the runs did: runs, errors (one opened whole), the log, what they printed
                             (shared with the migration execution and its report)
  view/CheckReceipt.jsx      a receipt drawn (of an action, of one batch): its two tables, what was asked, its rows chosen by outcome
  view/check-act.js          what makes a plan and an execution at once
  view/check-data.js         what the pages compute: labels and tones, a rule and a key in words, an action
                             found among many, the state of an execution, its batches as blocks, a line of the
                             log and where an error is in words (pure; tested)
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
| `/check/plan` | **the migration check plans, as documents**: each an icon of a sheet (its name, its databases, its actions, its version and when it was saved, whether it has changes not saved), or one a row of a list (`ItemGallery`, the switch at the top right, remembered: uiState `check-plan-list.mode`); a click opens it |
| `/check/exec` | the migration check executions: a tight list, each saying which version of which plan it was made from (as text: it follows none of it), a row opening it |
| `/check/plan/{id}` | [the page of a plan](#the-page-of-a-plan) |
| `/check/exec/{id}` | [the page of an execution](#the-page-of-an-execution) |
| `/check/exec/{id}/report` | [the report](#the-report) of an execution here |
| `/check/report` | [the migration check execution reports read from files](#reports-read-from-files): a list, each saying its state, its rows, its errors, which plan it was made from, what its file holds with it, when it was written; *Open a report file…* (in a browser *Import a report file…*) |
| `/check/report/{key}` | [a report read from a file](#reports-read-from-files) |
| `/check/report/{key}/exec` | the execution as it was, when the file of the report holds it: [the page of an execution](#the-page-of-an-execution), read only |
| `/check/plan/{id}/scope/{scope}` | a scope of the plan's own: the page of a scope ([dmt_core_scope.md](dmt_core_scope.md#in-the-app)) |
| `/check/plan/{id}/table` | the tables of the plan's own, as a page of their section ([The tables of a plan](#the-tables-of-a-plan)) |
| `/check/plan/{id}/table/{table}` | [the page of a table of the plan](#the-tables-of-a-plan) |
| `/database/…`, `/connection/…`, `/pool/…`, `/api/…` | the base resources, the same pages as in the migration tool, shown in the tool the reader is in ([The tools](dmt_impl_ui.md#the-tools)) |

**Nothing is made through a form of names.** *New migration check plan* makes a plan at once, with its default name, and opens it; *From a migration plan…* asks only which migration plan (*New migration check plan from a migration plan*); *Run* on a plan makes an execution, starts it and opens it. A name is changed on the page (`RenameButton`).

## The page of a plan

**It is shown in one of two modes**, as the page of a database is ([A page in two modes](dmt_impl_ui.md#a-page-in-two-modes)), switched at its top right beside *Add actions…* and *Run* and remembered for every plan (uiState `check-plan.mode`): its **overview**, the first, the plan as scenes filling the page under its head ([the scenes of the plan](#the-scenes-of-a-plan), the chips narrowing each database parameter to a scope in the bar of the viewport; **an action and a mapping are changed where they are drawn**: a row of the board opens its scene; a cell, a row, a line, the label *Settings*, the title of an action or a mapping start its edit there; the labels *Rows found by*, *Rows of the source checked* and *Rows of the target checked* of an action open their form; the **+** of the bar and a right-click hold what makes, orders or removes), and its **details**, its sections, without the scenes. The head is the same in both, so switching moves nothing above what changes.

In its details, from top to bottom, what a plan is made of, each a section:

| section | what it shows | what opens |
| --- | --- | --- |
| the head | the name, whether it can run (*can run*, or the number of errors), **the line of its version** ([A plan as a document](#a-plan-as-a-document)), *Add actions…*, *Run* (with changes not saved, it asks first), and under **⋯** its options and removing it. **A greyed-out button says why under the pointer** (`disabledWhy`): *Run* says the plan has no action, every action is switched off, or its errors, the first three with where they are and how many more are under *Problems* (`planRunWhy` of `check-data.js`); *Add actions…* and *New option set mapping* that the plan has no database yet | |
| **Parameters** | a card per parameter: its id as a chip, what it is bound to (the database with what it is reached through, or *bound to nothing*, or that it is gone), **its active reading: when it was read, how many tables and option sets**, **the tables of the plan** assumed to be in it (and the option sets they use), and **what of it is of concern**: how many tables and option sets of how many, with the scope saying so as it is named, *Facility:{Masters,Ledgers}*, opening it; a migration plan with what it gives (its table maps, its option set mappings) | *Change…* (bound anew), *Localize…*, *Add a parameter…*: the parameter dialog |
| **Tables** | **the tables of the plan's own** (`PlanTableSection`): each with its display and logical name, the database it is assumed to be in, its version (*2 of 3*), where it was copied from (*Legacy as read*, *会員 v1 of the plan*), how many actions read it, and **what it is against its database as read** as a chip (*As its database was read*, *Differs…*, *Not in its database as read*, *Its database not read*) | a row: [its page](#the-tables-of-a-plan); *Add a table…*: the questionnaire |
| **What it depends on** | [what is not found as expected](#what-it-depends-on), each thing once: what it is, what it names and what was expected of it, what is left out, the actions meeting it, and what can be done; nothing: said so | the buttons of each |
| **Actions** | a tight table **under a search** (a name, a table of either side by the name people read or its logical name, a parameter, the kind: `actionListFind`; how many of how many beside it, the order they run in kept): the action with its two tables, its kind, how rows are found, the rows checked, **how many columns are compared each way** as chips (wrapping in the cell, three a line when the table lays itself out), where its rules are from (the mark and the name of the migration plan on one line, the table map named only when it is of another table than the source, the whole sentence its tooltip; or *written in the action*), its problems. **A round mark at the start of a row chooses the action** (once more: none), and **Remove…** beside the search removes the one chosen, asking first (`check-plan-action-remove`, the question its own dialog asks): many are cleared without opening each | a row: the action dialog; its mark: chooses it |
| **Scopes of the plan** | the scopes kept with the plan (`ScopeSection`: [dmt_core_scope.md](dmt_core_scope.md#in-the-app)), held against the database of one of its parameters, chosen there | a row: the page of the scope; the buttons making one, importing one of a database |
| **Option set mappings** | the mappings of the plan's own | a row: the mapping dialog |
| **Problems** | what the plan says wrongly itself, with where (what is not found as expected is under *What it depends on*); nothing: said so | |

There is no list of the executions made from it: an execution froze the plan into a resource of its own and is none of it ([chk_impl.md](chk_impl.md#the-execution)); the executions say which plan they came from.

The scenes come after the actions: the table says what each action is, the scenes how the plan hangs together and where to change it.

## The scenes of a plan

**The plan is drawn so that it is read, and changed, where it is drawn** (`graph/check-plan-scenes.js`, `checkPlanProviderBuild`): a viewport of the flexible switch of cloud-dev-vis, its scenes generated from the plan (`check/plan/get`). **Every segment of a path is a scene**, so the path bar reads *Example check › Actions › 2. 会員基本情報 → 会員情報*:

| path | the scene | a click |
| --- | --- | --- |
| `/plan` | **the plan as a block board** ([dmt_impl_ui.md](dmt_impl_ui.md#the-block-board)): *Parameters* (each with its id and what it is reached through; how many tables of the plan are assumed to be in it; amber when bound to nothing or to what is gone), *Tables* (the plan's own, each with its parameter and the version its actions read; *not there yet*, and amber *differs*, against its database as read; a row opens its page), *Actions* (**numbered in the order they run**; *off* when switched off, *left out* when what it needs is not found; red or amber with errors or warnings), *Option set mappings*; a line from a mapping to the actions going through it (the two database parameters every action uses are named on its row when there are more than two, not drawn). Its view **By table**: every table an action reads from at the left, every table it looks into at the right, a line per action labelled with its number and how many columns it compares | an action, a mapping: its scene; a dashed row (*New action*): that command, asking for its first table |
| `/plan/actions` | **the actions in the order they run**, one under another, an arrow from each to the next | an action: its scene |
| `/plan/actions/{id}` | **one action**: its title (its name), the label **Settings** and beside it **a label for each of its basic things**, *Rows found by*, *Rows of the source checked* and *Rows of the target checked* ([below](#rows-found-by-rows-checked)), and its two tables. **Each column of the source says how it is compared** in a column of the card, *Compared as*, in the color of the way (*same value*, *same record*, *same id and name*, *same name*, *records alike: new_name or new_code*, *same option value*, *same label*, *via 連絡方法*, the steps of a pipeline in words, *Not compared*, nothing for a column without a rule; a lookup compared by its records, like a pipeline, is kept as written and changed in its form: `ruleWayOf` gives it `WAY_KEPT`); **a line from a column compared to the column of the target it is held against**, in the same color; a constant a card of its own joined to its column; **how a row finds its row as lines in a look of their own** ([below](#rows-found-by-rows-checked)). **Every line says how in its label** (its rule in a few words, `compareShortOf`; a constant's *constant*), and **every handle is drawn while reading too**, filled where a line ends, so where a line may be drawn from is seen before editing. **Two views** (`viewList`): *Compared*, where a column not compared has no line, and *And what is not*, where it has a line to **a card 廃棄 of its own**, labelled with why (dashed) — [what is not compared](#what-is-not-compared). **The labels stand in one column beside the source table**, one per row, as one more column of it (`labelBand: true` of the lane router, `sceneRouteApply`: each label a distance along its line, no lane in the band); those of the constants beside the target. The gap between the tables is as wide as those bands and the lanes after them (`labelBandOf`, `diagramLaneWidthOf`) | anything of it: [its edit](#edited-where-it-is-drawn), there; the label of a line: its line, with [its card](#the-card-of-a-line); the label *Rows found by* or *Rows … checked*: its form |
| `/plan/mappings` | the option set mappings of the plan, each with its two option sets and how many options are paired | a mapping: its scene |
| `/plan/mappings/{key}` | one mapping: its title (its name), the label **Settings**, its two option sets (value and label of each option); **each option of the source says what it is written as** in a column of the card, *Paired with*; a line per pair | anything of it: its edit, there |

**Narrowed by a table scope** ([dmt_core_scope.md](dmt_core_scope.md#narrowing-a-view)): the bar of the viewport holds a chip per database parameter its actions name (*Tables of source*, *Tables of target*), offering the scopes of the parameter's database and the plan's own, remembered per view (`scope.viewChosen`, `check-plan:{plan}:{param}`). **An action is drawn when each of its narrowed sides has its table in the scope** (`actionShownSetOf` of `check-data.js`); the option set mappings drawn are those the actions drawn go through (`checkPlanShownOf`). **What is drawn keeps the numbers and the order of the whole plan** (*4. エリア → エリア* stays the fourth), the board says how many of how many are in the scope, *Find an action…* looks among those drawn, and the commands still work on the whole plan. A scope keeping none: the board says so. Only a table scope: option sets follow the tables.

**A click never opens a menu.** A click on a thing goes to its scene, changes it where it is, or, for what is no value of a draft (how the rows of an action are found, which are checked), opens its form; what can be *done* with a thing is a right-click ([Commands](#commands)).

### Rows found by, rows checked

**After its two tables, an action has its basic things: how a row of the source finds its row, and which rows of each side are checked.** Each has **a label of its own beside *Settings***, saying its value in a few words (`actionLabelListBuild`):

| label | says | its color |
| --- | --- | --- |
| **Rows found by** (a row comparison) | *the same id*, or *key* with its columns (a pair said once where both sides name it alike: *key new_name, new_code*) | amber, as the lines drawing it |
| **Rows of the source checked**, **Rows of the target checked** | *every row*, or the conditions in words ([Which rows are checked](chk_impl_action.md#which-rows-are-checked)) | blue once a condition narrows the rows, grey for every row |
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

**A line of a column says how that column is compared, and a click on it (or on its label) opens the same fields as the form of the action** (`RuleFields` of `view/CheckPlanDialog.jsx`, drawn in the edit card of the framework by `lineCardGet`: `view/CheckRuleCard.jsx`): the way (*The same value*, *Through steps*, *Lookup*, *Option set*, *Not compared*), the column of the target, the steps of a pipeline, the way a lookup or an option set is compared (a mapping of the plan, of a migration plan, or its own pairs), why it is not compared, a note; and **Take the line away**. A click on a label while reading starts the edit on that line, its card open.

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
| `/plan` | **New action…** (the table read from, searched in the tables of concern of the database parameters; the table looked into, the likeliest tables first, each saying how likely; row comparison or row count; then its scene), **Actions from table maps…** (tick the table maps), **Add a database parameter…**, **Add a migration plan parameter…**, **New option set mapping…** (two option sets, paired by value then label, then its scene), **Import an option set mapping…** (a mapping of a migration plan given to the plan; its own name or **an alias** typed; copied into the plan, `check/plan/choice/import`), *Options of the plan…*, *Run the plan*, and **Find an action…** | an action (as below, with *Open*), a parameter (*Another database…* or *Another migration plan…*: bound anew, its scopes kept; *Reached through…*; **Localize what the plan uses…**; *Open the database*; *Remove it…*), a mapping (as below, with *Open*) |
| `/plan/actions` | **Find an action…**, *New action…*, *Actions from table maps…* | an action |
| `/plan/actions/{id}` | **Rows found by…** (the same id, or a key: the pairs of columns ticked), **Rows of the source checked: a condition…**, **Rows of the target checked: a condition…** (a column of that table, a condition of its type, a value typed: added to the conditions), *Every row* of each, **Run it earlier / first / later / last**, **A constant for a column…** (a column of the target, then its value), *Switch it off / on*, *Remove it…* (asks to be sure), *Find an action…* | the line of a rule: *Remove the rule*; a constant (its card, its line): *Remove the constant*; **the label *Rows found by*, the operator AND, a line of the key**: *Its form…*, *the same id* (greyed out when it is so already), *a key of columns…*; **the label *Rows of the source checked* or *of the target checked*** (of a row count, *counted*): *Its form…*, *Add a condition…*, **the conditions said at once** its table has the column of (*Changed after a time*, *Not changed since a time*, *Made after a time*: the time typed next; *Active rows only*), *Every row* |
| `/plan/mappings` | *New option set mapping…*, *Import an option set mapping…* | a mapping |
| `/plan/mappings/{key}` | *Pair them again*, *Remove it…* | |

**Find an action…** is how one pair of tables is reached among hundreds: the panel lists the actions in the order they run and leaves those holding every word typed in their name, their tables (the name people read or the logical name), their parameters or their kind (`actionListFind`, the search of the list *Actions* of the page); choosing one goes to its scene.

**The scenes are given what they do** (`act`: call the api, go to a page, read the plan again, go to a scene once it is read, open a dialog), so the modules know no store and are tested as they are. A link of the viewport is a scene or a page of the app (`linkOpen` answers `go:`); the only forms opened from it are those of the two basic things of an action, by the commands *Its form…* (`act.dialogOpen('check-plan-action', { isIdentify | filterKey })`).

**A change is seen as soon as the plan is read again, and the plan is read first** (`act.reload`): the page asks for `check/plan/get` alone, gives the viewport its new provider (it stays in the scene it shows; a command that made something goes to it, `sceneGo`), and only then lets the rest of the app (the side panel, the lists) read itself again, without waiting for it. Reading everything first is what made a change slow to show ([dmt_impl_project.md](dmt_impl_project.md#the-workspace-object): what a call costs).

**An imported mapping is the plan's own copy** (`check/plan/choice/import { param, key, name }`): its option sets are those of the database parameters standing for the two databases of the migration plan, its pairs and what a value without a pair does as the migration plan has them, under the name given (an alias) or the migration plan's; it remembers where it came from (`from: { param, key }`). A plan given no database parameter for a side of the migration plan cannot take it, and says so.

The viewport opens **as large as the window** with the button at the end of its bar ([dmt_impl_ui.md](dmt_impl_ui.md#the-diagrams)).

## A plan as a document

**A migration check plan is read and kept as a document is** ([chk_impl.md](chk_impl.md#a-document-in-versions), [dmt_core_plan.md](dmt_core_plan.md#a-document-in-versions)): the plans are drawn as sheets of paper, a plan has versions, its changes are saved, a version is read whole. A migration plan is kept the same way, by the same views given its kind (`view/plan-kind.js`: the version bar, its dialogs, *Run* or *Execute…* with changes not saved).

- **The line of its version**, under its title in both modes (`PlanVersionBar`): the version read (*Version 2 of 3*, a lock when it is kept as it was), when it was saved and what it was said to be (one line, whole under the pointer), *changes not saved* when there are; then **Save into version 2**, **Save as a new version…** (a note said with it), **Discard…** (asked first), **Versions (3)**. Greyed out, each says why (`saveWhy`): nothing changed; the version is kept as it was, an execution being made from it (*save as a new version*).
- **The versions** (`check-plan-versions`): a list, the latest first: its number, when it was saved, its note, *read now*, *kept as it was*; **Read** opens it whole, **Check out** makes it the one read and changed (greyed out while the plan has changes not saved, saying so).
- **Run with changes not saved** asks first (`check-plan-run`, `ChoiceCards`): *Save into version N* (greyed out, with why, when it is kept as it was), *Save as version N+1* (the usual), or *Run them as they are* (the execution says so); then it runs. An execution keeps the version it was made from as it was.

### A plan read as a document

**A plan read whole** (`CheckPlanRead`, a large `DetailDialog`, `isLarge`): a version of a plan (from *Versions*), or **the plan an execution froze** (the badge of its page): **as a document** (`CheckPlanDocument` on the general `DocumentSheet`: its title, a line saying which version and when, or when it was frozen and what it was made from; *1 What it is given*, each parameter and what it was bound to; *2 Actions*, each numbered 2.1, 2.2…, with its tables, how its rows are found and which are checked, where its rules come from and its rules as a table, a rule left out said with why; *3 Option set mappings*, each with its pairs; *Not found as expected*; for a frozen plan *Left out of the run*; *Problems*), or **as its scenes**, read only (the provider given nothing to do: no edit, no command, no dashed row making something). The switch at the top right, remembered (uiState `check-plan-read.mode`); a version read can be checked out from there.

A migration plan is read whole the same way (`MigPlanRead` of `view/MigPlanDialog.jsx`, uiState `mig-plan-read.mode`): a version of it, the plan a migration execution froze, the plan the file of a migration execution report holds; as a document (`MigPlanDocument`: its parts one after another) or as its canvas, read only.

## What it depends on

**What a plan takes from outside, and is not found as expected, is listed with what can be done about it** (`DependSection` of `view/CheckPlanDepend.jsx`, from `dependList` of `check/plan/get`; [chk_impl.md](chk_impl.md#dependencies)). A row per thing, however many actions meet it:

| what (a chip in the tone of its effect) | named, and expected | left out | met by | what can be done (`dependFixListOf`) |
| --- | --- | --- | --- | --- |
| *Table not found* | `source.new_unit`, *expected: 部屋* | the action | its actions | **Another table…** (`check-plan-rebind`: every version of every table of the plan, the one of the same display name first); of a table a lookup refers to: **Copy it into the plan** (from its database as read) |
| *Version not found* | `target.new_member v7` | the action | | **Another table…** (a table of the plan or another version of it) |
| *Another table read* | *expected: new_memberbasic → new_member* | nothing | | **Take it as it is**, **Another table…**, **The table…** |
| *Column not found* | `target.new_area.new_title`, *expected: Title · String* | the rule (of a key or a condition: the action) | | **Another column…** (a column of the table read), **Drop its rules…** (not for a key or a condition, asked first), **The table…** (to put the column back into it), *The action…* when one action meets it |
| *Column changed* | *expected: type String → Memo* | nothing | | **Take it as it is** (`check/plan/depend/accept`), **The table…** |
| *Not in its database yet*, *Differs from its database* | `target.new_memberarchive` | nothing | | **The table…**; of a table that differs, **Copy it again** (a new version from its database as read, its actions moved to it) |
| *Bound to nothing*, *Bound to what is gone*, *Reached through nothing* | the parameter | its actions do not run | | **Bind…** |
| *Table map not found*, *Mapping of the migration plan not found* | | the action, the rule | | **Localize…**, **Bind…** |
| *Option set not found* | | the rule | | **Copy it into the plan** (from its database as read), **Bind…** |
| *Scope narrowing nothing* | | nothing | | **Bind…** (its scopes) |

A button that cannot be used says why (a table of the plan it does not name, a database not read). **Localize…** (`check-plan-localize`, also on the card of a parameter and in its right-click commands in the scenes) says what is copied: of a database, whose tables are the plan's already, the option sets they use that the plan lacks and whether the scopes of the database it is narrowed by are copied too. Of a migration plan: how many actions take their rules from it; its rules and the way rows are found are written into them, the option set mappings they go through copied into the plan. No action changes otherwise.

## The tables of a plan

**What the actions check are tables of the plan's own** ([chk_impl.md](chk_impl.md#the-tables-of-a-plan)): the section *Tables* of the details lists them, the board draws them, the side panel holds them under their plan (`/check/plan/{id}/table`, renamed by their path). **The page of a table** (`CheckPlanTableDetail`) shows, from top to bottom:

| part | what it shows | what it does |
| --- | --- | --- |
| the head | its display name, its logical name, the database it is assumed to be in, the version shown of how many; a chip of what it is against its database as read | **New version** (the latest copied: its actions read the one before until they are moved), **Copy again from its database** (greyed out with why: its database not read, or without a table of its name), ⋯ *Assumed to be in another database…*, *Copy it as another table…*, *Remove…* (greyed out, with why under its words, while actions read it) |
| *What it is* | its names, where it is assumed to be, **where it came from** (said, never a link), its entity set, its id and name columns, its note | *Change its names…* (of the latest version) |
| *Against its database as read* | as it was read; or the columns more there, those it lacks, those of another kind; or that the database as read has no table of its name (not made yet, or not read since: read from there when the plan runs) | |
| *Versions* | each version: when it was made, its note, its columns, how many actions read it; the one shown marked | a row shows its columns; **Its actions here…** moves the actions to it (a dialog ticking them, all to start with) |
| *Columns of version N* | each column: its names, its type, its option set (said when the plan lacks it), the tables it refers to | **only the latest version is changed**: a row opens its column (names, type, option set, tables referred to, picked among those of its database; *Take it out of the table*); *Add a column…*; on another version both are greyed out, saying why |
| *Read by* | the actions reading it, as their source or target table, the version each reads, left out or not | a row opens the action |

**A table is added as a questionnaire** (`CheckPlanTableAdd`, the general `StepDialog`): *From where* (cards: *A database, as it was read*; *Another table of the plan*, a version of it; *A new table*), *Which* (the database and its table as read, searched; a table of the plan and its version; or the logical and display name of a new one), *Where* (the database parameter it is assumed to be in: the one it came from to start with), *Names* (its logical name, refused while the parameter holds a table of that name, said under the field), *Review*; then **Take it into the plan**, and its page.

**An action reads a table of the plan and a version of it**: in the form of an action, the tiles *Source table* and *Target table* say the table, its database, its logical name and the version (*version 2 of 3*), amber when the action names a table the plan does not hold; a click opens **which table it reads** (`ActionSideDialog`: every version of every table of the plan, the latest marked; saved, what the action expects is held against it and what differs is said under *What it depends on*).

## The forms

Every form is a dialog (`FormDialog`, `DetailDialog`), registered in `checkPlanDialogs` / `checkExecDialogs` and opened with `store.dialogOpen`.

| dialog | what it asks |
| --- | --- |
| a parameter | its type; a database and **what it is reached through when the plan runs** (a connection of it, a pool of it, or the connection it is bound to), then **its tables of concern and its option sets of concern**: each a scope of the database or of the plan with, beside it, the groups of it (`ScopeRefField`; none: everything read; for option sets also those the tables of concern use); or a migration plan; its id in the plan (given when left empty) |
| **actions added** | **a questionnaire, one question a step** ([below](#adding-actions)) |
| **an action** | large, in three parts: **its basic things as tiles alike** (`ActionBasics`, of the general `FactTile`, the source at the left and the target at the right, the tiles of a row as high as each other): *Source table* and *Target table* (the name people read, the parameter and the logical name under it), then ***Rows of the source checked*** and ***Rows of the target checked***, then ***Rows found by*** across both (`isWide`: it is of both tables), each but the tables **a button opening its form** (the whole tile, a pencil at its right; a row count: the rows counted on each side, and no *Rows found by*); its settings (batch size, enabled or not, a note, its label standing on the border of its field), saved together; **its name is changed, and the action removed, from beside its title** (`titleAction` of the dialog: a pencil opening a small form, the default name, of its two tables, said; a bin asking first); **the column rules** as a table (source column, how it is compared as a chip, target column, the rule in words), a row opening the rule. Taken from a table map, the rules are read-only with *Write them into the action*; *A constant column* adds a rule starting from nothing. *Try it* runs the action on its first rows and shows the receipt in place |
| **a column rule** | how the column is judged the same, as a switch of five (*The same value*, *Through steps*, *Lookup*, *Option set*, *Not compared*); the target column, **the likeliest columns offered first, each saying how likely**; then what the way needs: the step editor with a value tried and **the pipeline drawn as it is edited** (a check meets in the middle; *Steps on the target value too*), the three ways of a lookup (the name beside the id standing under *the same id*; **the same values in the records referred to**: the table of each side's records, chosen when its lookup refers to several, and the pairs of their columns as a logic expression, `LookupRecordFields` with the general `LogicEditor`, starting from the primary names, drawn under it by `LogicDiagram`: the pairs at the left, AND / OR / NOT, *The same record* at the right), the three of an option set with the mapping chosen among those of the plan and of its migration plan parameters, the reason of a column not compared |
| **how a row finds its row** (*Rows found by*) | a form of its own (`IdentifyDialog`), opened from its tile or from its label in the scene: *The same id*, or *Found by key* with its pairs of columns, each with steps on the source value; a key lacking a column cannot be saved, and says so. Taken from a table map, it starts from what the map says and is written into the action when saved (said first) |
| **which rows are checked** (*Rows of the source checked*, *Rows of the target checked*; of a row count, *counted*) | a form of its own (`FilterDialog`), opened the same two ways: the filter editor of nested conditions with **Common conditions** beside its top group (the conditions said at once: `ActionMenu` `isLabelShown`), what they read as, and **the filter drawn** (`LogicDiagram`: the conditions, AND / OR / NOT, *Kept*). The form of the target's rows says first what they mean: a row whose row in the target they leave out is not checked, a row with none is still missing |
| an option set mapping | a name, the two option sets (each chosen from a database parameter), every option of the first with the option of the second it is written as (*Pair by value, then label* proposes), and what a value without a pair does |
| the options | batch size, page size, batches at once, rows kept per outcome, tries |
| a version saved, changes thrown away, the versions, Run with changes not saved | [A plan as a document](#a-plan-as-a-document) |
| localized, another table or column, rules dropped | [What it depends on](#what-it-depends-on) |
| a table added, a column, the actions of a table moved to a version, where a table is assumed to be, its names, its removal | [The tables of a plan](#the-tables-of-a-plan) |

**The dialog of an action is shown in one of two modes**, switched at the top right of its head beside *Try it* (`PageModeSwitch`, remembered for every action: uiState `check-plan-action.mode`): its **form** (above), the first, and **Visual**: **its scene alone**, the scene the plan's overview draws of it (its two tables, a line per column compared, its labels *Settings*, *Rows found by*, *Rows of the source / target checked*, its two views), **changed where it is drawn** as there (`DiagramScenes` with the provider `actionProviderOf` of `graph/check-plan-scenes.js`: the plan's provider narrowed to that scene). Nothing there leads to another scene: it is the root of its provider, its path bar names nothing above it (the framework's `switchPathChainFrom`: a provider whose root is deep names no scene above it), no scene stands under it, and the commands going to another scene (*Find an action…*, *Open*) are left out. A form of this action a command asks for (how its rows are found, which rows are checked, a constant) opens in this dialog; the action removed, or a page gone to, closes it. What it saves reads the plan and the action again, and the page behind.

A dialog of an action keeps one size while it is open, in either mode (`isLarge`); a rule is a second dialog over it. What a dialog saves is checked by the backend, and what it refuses is said in the dialog.

### Adding actions

**Actions are added as a questionnaire, one question a step** (`CheckPlanActionAdd`, the general `StepDialog`: [dmt_core_principle.md](dmt_core_principle.md#leading-a-person)), in a dialog of one height, the steps as segments at its top. The steps asked follow the answers so far (`actionAddPathOf` of `check-data.js`); going back and changing an answer keeps the others.

| step | the question | the answers |
| --- | --- | --- |
| *What* | what should the action check? | **cards**: *Row comparison* (chosen to start with), *Row count*, each saying what it checks. Asked first even though rows are compared most often: it says what an action is |
| *How many* | one pair of tables, or several at once? | cards: *One pair of tables* (chosen to start with), *Several pairs at once*. **The two lead to different steps** |
| *From where* (several) | where do the pairs come from? | cards: *The tables of concern, paired*, *The table maps of a migration plan* (greyed out, with why on the card, when the plan is given no migration plan or when a row count is added: a row count takes no rules) |
| *Databases* (but from table maps) | which databases does it read? | the database read from and the one looked into, each saying how many tables of concern it has; the first two parameters to start with |
| *Tables* (one pair) | which two tables? | the source table, then the target table, the likeliest ones offered with how likely (the likeliest taken while none is chosen); a table of the plan says so. **The target may be a copy of the source table, made for the target database** (first among the target tables while the target holds no table of the plan of its name): a table the target does not have yet, checked there when the plan runs |
| *Pairs* (several, of concern) | which pairs of tables? | every source table of concern with its likeliest target, ticked or not (`TablePairList`); a row's target may be **a copy of it, made for the target** (`targetMakeList` of the list: what a caller makes of the source, under the search of the targets) |
| *Table maps* (several, from a migration plan) | which table maps? | the table maps of the migration plan parameter (chosen when there are several), ticked |
| *Columns compared* (a row comparison, but from table maps) | how are the columns compared at first? | matched by their names and types, but the columns left out (kept for the next time) |
| *Review* | add this action? / add these *N* actions? | what it checks, the databases or the migration plan, the pairs (the first eight, the display and the logical name of each table, and how many more), how the columns are compared; then **Add** |

*Next* is greyed out until the step is answered and says what it lacks (*Choose the source table and the target table.*, *Tick at least one pair.*); *Back* goes one step back (on the first question it says there is none), a segment of the bar already passed goes back to it, answers kept. *Cancel* and Escape close it, adding nothing; a click beside it does not, so a stray click never loses the answers.

## The page of an execution

| part | what it shows |
| --- | --- |
| the head | its state as a chip and in a sentence; *Run* (*Resume* when it is paused), *Pause*, ***Export a report…*** (at any moment, [A report as a file](#a-report-as-a-file); also *Export a report of {name}…* in the menu of the header), its folder, and under **⋯** removing it |
| the figures | actions done of all (and how many clean), batches done of all with a bar, rows checked, and **the five outcomes each in its tone** (same green, different amber, missing red, ambiguous violet, not judged red; a zero grey) |
| **What it runs** | **the plan it froze, as a badge** (*Plan: Example check, version 2*: which version of which plan it was made from, said; `FrozenPlanChip`) **opening the plan as it was frozen, read only, in a large dialog** ([A plan as a document](#a-plan-as-a-document)), never the plan, which may have changed since; each database parameter with what it is reached through, as links; when it was frozen and with which options (the batches at once are an upper bound); the actions left out when it was frozen, and why |
| **Workers** | a [block map](dmt_impl_ui.md#block-maps) of [the workers](chk_impl.md#workers) of the last run: **a row per database parameter, a block per worker** (not asked yet, answering and free, at work, not answering), the row saying how many answer. A block says its account, its connection, what it works on now (an action and its batch, or the cutting of its batches), the tasks it did, the batches it gave back, its failures in a row, when it was asked and, not answering, when it is asked again, its last error; it opens its connection. While a run waits because no worker of a parameter answers, a warning above says so and when it asks again |
| **Batches** | a [block map](dmt_impl_ui.md#block-maps): **a row per action, a block per batch in its state** (waiting, going, done with every row the same, done with rows that are not, failed), counted in the legend. A block opens its batch: its range of ids, its counts, its rows that are not the same |
| **Actions** | a table: the action, its state, batches done, and the counts by outcome as columns of numbers. A row opens its receipt |
| **Report** | once complete, the link of its report; before, that it is kept when every action is done, and is written as a file as it is now |
| **Errors** | [every error the runs met](chk_impl.md#what-the-runs-did) (`CheckRunLog.jsx`): its level as a mark, when, the run, what (a batch, cutting the batches, asking the workers, a worker, a batch given back, a crash, the run, rows not judged), where (*部屋 → 部屋, batch 2*), the attempt (*1, tried again*, *2, given up*), its first line; how many errors and warnings at the right. A row opens it whole, its trace with it, as lines picked and copied (`LogList`) |
| **Runs** | every run: when it started and stopped, how it ended (every action done, paused, failed, ended without saying so), where (host · process), its requests, its error |
| **Log** | the log of what the runs did, a line each (`LogList`: picked and copied): its level, when, the run, the line in words (`logLineText` of `check-data.js`, by its kind); *Warnings and errors* narrows it |

**Narrowed by a table scope**, as the scenes of its plan are ([dmt_core_scope.md](dmt_core_scope.md#narrowing-a-view)): beside *Batches*, a chip per database parameter its actions name (the scopes of its database, and those of the plan it was made from while that plan is there: a scope is a set of names held against its tables, never a part of it), remembered per execution (`check-exec:{exec}:{param}`); *Batches* and *Actions* show the actions whose narrowed sides have their tables in the scope, said in a line under the chips (*11 of 31 actions shown*), **the figures at the top staying those of the whole execution, and said so**. Its report narrows *By action* and *Batches* the same way, by the same remembered choice.

While a run goes the page reads again every second; when it ends, everything is read once more (the graph and the lists: its report is there). The states of the batches are `BATCH_STATE_LIST` and `checkBlockMap` of `check-data.js`, those of the workers `WORKER_STATE_LIST` and `workerBlockMap` of `blockmap/block-data.js` (from `workerList` of `check/exec/get`), each given to the general `BlockMap`.

**A receipt** (`ReceiptView`, in a `DetailDialog`), **of an action or of one batch of it** (a row of *Actions*, a block of *Batches*: the same view, the batch's rows and counts alone, its ids and state where the action says its result): what was asked, its **two tables as `database.table → database.table`, each logical name light after it** (`TablePair`), the kind, how rows are found, the rows checked, the result with the batches done, the columns that differ with how often; then **its rows, the main of it**: a table of every row (`RowTable`: the id of its row of the source; of its row of the target when rows are found by a key, or when it has another id; its outcome; its batch; for a different row each column with the value of the source, and what it became through its steps when there are steps, and the value of the target; for another outcome, why: the key no row has, how many rows have it), **chosen by outcome with small filters, several at once** (`FilterChipSet`: *Checked* and one chip per outcome with its count; at first the outcomes of a problem there are rows of). The rows are read from the run folder, of the outcomes chosen together (`check/exec/outcome/list { outcomeList }`, answering how many rows of each outcome the action or the batch holds), listed outcome by outcome, what differs first (`ROW_ORDER`), so a few rows that differ are never lost behind thousands that are missing; the first 300 are shown. A trial, and a report written without the execution, list the first rows of each outcome the receipt carries. **It does not say yet which columns the action does not compare, nor why** (a party list among them, never read: [Columns no row answers](chk_impl_action.md#columns-no-row-answers)): a row is *the same* in what was compared, and only the plan, and the plan an execution froze, say what was not ([dmt_impl_TODO.md](dmt_impl_TODO.md#migration-check)).

### What the runs did

**The errors, the runs and the log are what the runs of an execution did, told from its journal each time it is read, never kept** ([chk_impl.md](chk_impl.md#what-the-runs-did); `dmt/run/run_log.py`, shared by both kinds of execution). They are drawn by one module (`CheckRunLog.jsx`: `ErrorSection`, `RunSection`, `LogSection`, and `PrintedSection` for the end of what the detached runs printed), on the page of an execution, on its report, on a report read from a file, and on the page of a migration execution and its migration execution report ([dmt_core_mig_exec.md](dmt_core_mig_exec.md#in-the-app)).

## The report

`CheckReport.jsx`. The page of the item under a complete execution (and, before that, of what it found so far, said so), and of a report read from a file: the same figures, **what it was made on** (the execution, its state, the plan it froze as the same badge, when it ran and when the report was written, each database with what it was reached through and which reading its tables are of, the batches), **the errors**, the receipt of every action as the table of the execution page, the batches, **the runs, the log** and **what the runs printed** (its end, where a crash says what happened), as [the page of an execution](#the-page-of-an-execution) draws them. A report of a version before says it has no runs, log or errors. *Export a report…* in its head.

### A report as a file

**Export a report…** (the page of an execution, its report, the menu of the header on either) **is a questionnaire** (`check-report-export`, `StepDialog`), whatever the state of the execution; a migration execution writes its migration execution report through the same one (`ReportExportDialog` given `kind`: `check` or `mig`, `mig-report-export`):

| step | the question | the answers |
| --- | --- | --- |
| *The plan* | should the file hold the plan the execution ran? | *With the plan, as frozen* (to start with), *Without it* (the report says where its plan came from) |
| *The execution* | should the file hold the execution as it was? | *With the execution, as it was* (how many rows, files and bytes it adds: `check/exec/export/size`), *Without it* (to start with: each receipt carries the first rows of each outcome) |
| *The file* | one YAML file, or a zip? | *One YAML file* (greyed out with the execution, saying why: only a zip holds files), *A zip of YAML files* |
| *Review* | write this report? | the execution, its state now (not complete: said, the report says what it found so far and why it stopped), what goes in, the file, where; *Choose where…* (the system's dialog), in a browser *Download* |

### Reports read from files

A report file dropped on the window, or opened from the menu of the header or the list of reports, **is opened as External** ([dmt_impl_file.md](dmt_impl_file.md#in-the-app)) and shown at `/check/report/{key}`, under *Migration check execution reports* of the side panel and the overview. Its page is the report as it was written (its state *when the report was written*), and:

- the bar of its file says **Read only**: *Save as…* and *Close…*, no Save nor Discard;
- **In its file**: a card per thing its file may hold with the report, *The plan, as frozen* (*Read the plan*: the dialog the plan of an execution opens in, as a document or its scenes) and *The execution, as it was* (*Open the execution*: `/check/report/{key}/exec`), **each greyed out when the file was written without it, saying why** (export it again with it, from the execution);
- what it names (its execution, its databases) is a link while it is here, else its name as said (`SaidLink`): it follows none of it;
- a receipt opens with its first rows of each outcome, every row when the file holds the execution (read from the run folder it carries); a batch opens its rows only then (the blocks say so);
- an imported one is removed under **⋯**.

**The execution as it was** is the body of the page of an execution (`ExecBody`), read only: no Run, Pause or Remove; its plan from the file (or the badge greyed out, saying why), its workers, batches, actions, errors, runs and log as they were, its receipts and rows from the file; *The report* leads back.

## Look

- The kinds have their own marks (`resource.js`): the tool a shield and a plan a list to do, teal; an execution a check mark and a report a checked file, green.
- **Amber is how rows are found** wherever it is drawn: the label *Rows found by*, the lines of the key and AND in a scene, the mark of its tile in the form.
- The ways of comparing are small outlined chips of one tone each (`COMPARE_COLOR`), the same on the plan page, in the action dialog and in the scenes' notes; the outcomes have one tone each everywhere (`OUTCOME_COLOR`, `OUTCOME_TONE` for blocks).
- A time is shown with its zone (`timeShort`); a path and a logical name are never monospace.
- Every text goes through `t()`; the Japanese of the tool is `i18n-ja-check.js`, merged into `i18n-ja.js`. Words the migration tool already has keep its Japanese; where a word means something else here it is another English text (*Check action*, *Run time*; *Rows checked* of a plan, the rows it will check, against *Checked rows* of an execution, those it did), never a second meaning of one key.

## Tests and checking

`app/frontend/tests/check.test.mjs`: the steps of adding actions as the answers lead along them, why a plan cannot run, the operators as the renderer reads them, a rule and a key in words, the counts, the state of a batch and of an execution, the blocks of the batches, **the scenes of a plan** (the board with its numbered actions and the line from a mapping, no link opening a menu, the view by table, the actions in order, an action with the way of each column in its row, a line per column compared and its constant, the label of its settings, a mapping), **the two basic things of an action** (a label each beside the settings, placed one after another; the line from id to id, a key of one column, a key of several through AND under the target table; their handles; nothing of them a value of the draft; a row count with a label per side), **their commands** (scene by scene, greyed out with why, the order changed, a removal asked first, a new action and a constant asked state by state, none for a value; a click on a label opening its form, a right-click on it or on a line of the key changing that thing; an action found by its name or its tables) and **what is edited where it is drawn** (an action: a cell and its line following each other, a way refused where the target has no column, the name typed in the title, the draft read back rule by rule, the rules of a table map kept while none is changed, the label of every line, the view of 廃棄 with a 廃棄 per column and a line dropped on another's moved to its own, the rule set in the card of a line read back as set, a line let go searching the target and a column with a line having it moved, a line of the key put back when taken away or moved and a line let go on its handle moved to the handle of its column; a mapping: its cell and its line, its name, a value without a pair), the tool a path is shown in, that every label of the tool has its Japanese, **a plan read in versions** (which one, its changes, why they cannot be saved), **what the runs did** (a line of the log worded by its kind in either language, where an error is, the levels counted), **what the file of a report holds** (why a part of it cannot be opened), **what is not found as expected** (what it names, what was expected, what can be done, of the kinds of the tables of a plan too; a plan whose actions are all left out saying so), **a side of an action** (the table of the plan and the version it reads, an action of a plan frozen before its tables naming one by name, a scope narrowing by the logical name read, where a table came from in words) and **the board of a plan** (no execution, an action left out, a parameter bound to nothing with its tables counted; read only, no command, no edit, no dashed row). The pages are looked at with Playwright against `dmt serve` on the example, light and dark, English and Japanese, as [dmt_impl_ui.md](dmt_impl_ui.md#look) says; `?target=migration-check` shows the executable holding this tool alone.
