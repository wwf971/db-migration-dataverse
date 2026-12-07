<!-- The tool Migration check input in the app: kept simple on purpose. Its landing page, the list of a kind, the page of each resource (a plan, an action, a scope, an option set mapping) and the forms it is changed in, a table found by words, packs written and read, a resource as Excel; what it reuses of the Migration check. The tool: chk_impl_input.md. The modes of the app: dmt_impl_ui.md#modes. Parent document: chk_impl_input.md -->

# Migration check input in the App: Design

**The tool Migration check input** ([chk_impl_input.md](chk_impl_input.md)) is the one tool of [the input mode](dmt_impl_ui.md#modes), with the root `/check-input`, and the only tool of the executable `MigrationCheckInput`. **It is kept simple on purpose**: the people using it did not build it, and write a few kinds of things. A kind is a list; a resource is a page of a few sections; each section is changed in a form of its own and saved at once. No versions, no canvas, no execution.

```text
app/frontend/src/
  view/CheckInput.jsx            the route, the landing page, the list of a kind, removing
  view/CheckInputPiece.jsx       what every page shares: the name of a resource, what it lacks, its buttons, a table found by words
  view/CheckInputAction.jsx      an action: its page and its forms
  view/CheckInputPlan.jsx        a plan
  view/CheckInputScope.jsx       a scope
  view/CheckInputChoiceMap.jsx   an option set mapping
  view/CheckInputPack.jsx        a pack written and read, a resource as Excel
  view/check-input-data.js       its words, and the adapters between the format and the forms it reuses
  view/check-input-act.js        what its buttons do: every one an api, then everything read again
  view/CheckInputImport.jsx      in the Migration check: a pack of the input tool read there
  i18n-ja-check-input.js         its Japanese
```

It is built of what the app has: the header line, the path bar and the side panel are drawn from its graph ([As resources](chk_impl_input.md#as-resources)) with no code of their own; its pages are the kit's (`Page`, `Section`, `FactTile`, `DataTable`, `ReorderTable`, `ItemGallery`, `FormDialog`, `StepDialog`, `NameTickList`).

## Pages

| path | what its page shows |
| --- | --- |
| `/check-input` | **the landing page**: the four kinds as tiles alike (what each is, how many, how many not complete, *New*); *Import a pack…*, *Export a pack…*; where tables are found (the databases of the input workspace, *Import a database or a connection…*); where everything is kept (the folder) |
| `/check-input/{kind}` | the resources of a kind, as icons or a list (`ItemGallery`, remembered: uiState `check-input-list.mode`): name, what it holds, what is to put right, what names it, when it changed; ⋯ of a row: *Duplicate*, *Remove…*. *New* makes one at once and opens it (a scope is asked what it is a set of first) |
| `/check-input/plan/{id}` | **Basics** (its two sides as tiles alike, its options), **Actions** (in the order they run, dragged into place: `ReorderTable`; *Add actions…* ticks actions there, *New action in this plan* makes one and opens it; a row taken out stays an action), **Scopes** |
| `/check-input/action/{id}` | as the sheet of an action reads: **Basics** (its two tables as tiles, what it checks), **Rows checked** (a tile a side), **How a row finds its row**, **Column rules** (every rule, then the columns of the source without one; found by words; a click opens the rule) |
| `/check-input/scope/{id}` | its items (typed, or ticked among the names of a database), its groups |
| `/check-input/choice-map/{id}` | its two option sets as tiles, what a value it lacks does, its pairs |

Every page of a resource has *Excel…*, *Export a pack…* (itself ticked to start with) and ⋯ (*Duplicate*, *Remove…*: asked first, saying what names it), its name changed by the pencil beside it, and **what it still lacks under the title of the section it is about** (`ProblemLines`: an error in red, a thing to look at in amber), worded by its code (`problemText`).

## How things are made and changed

- **Made at once, with no form** ([Leading a person](dmt_core_principle.md#leading-a-person)): a default name, its page shown. An action stays unnamed and is shown by its two tables.
- **A draft until saved**: a form holds what is typed and writes it once, on *Save*; closed otherwise, nothing is written. The page reads the resource again after every write.
- **A control that cannot be used says why**; what is not complete is said on the page, and nothing is greyed for it.

### The tables of an action

*The tables of the action* asks both sides at once, each: where it is looked for (a database of the input workspace, or *No database: written by hand*), then **the table, found by typing a part of its name** (`TableSearchField`: `check-input/table/search`, a line under it saying how many match). The source chosen, the target table of the same name is offered. On *Save* the columns of each are copied in (`check-input/table/take`), and, when no rule is written yet, **the column rules are proposed from the columns** (`check-input/rule/propose`), said in the notice with how many are compared and left out. Nothing of the database is kept but a line saying where the table was copied from. *Columns…* changes the columns by hand.

### What is reused of the Migration check

**One way to say a rule, a filter and a key, wherever it is said**: the forms are those of the Migration check (`view/CheckPlanDialog.jsx`: `RuleEditor`, `FilterDialog`, `IdentifyFields`), given an action of the format in the shape they read (`actionDetailOf` of `check-input-data.js`):

| | the format | the forms |
| --- | --- | --- |
| a mapping a rule goes through | `{ ref, name }`, or its own `{ optionList, onMissing }` | `{ from: plan, key }`, `{ from: inline, … }` (`ruleToTool`, `ruleToFormat`) |
| the mappings to choose from | the `choice-map` resources | the mappings of a plan (`plan.choiceMapList`, key: their id) |
| a table a lookup refers to | read from the database the side was last looked for in, and **kept with the action when the rule is saved** (`referredList` of the side) | `detail.recordTableRead` |

So the format never takes a key of the tool, and a way of comparing added to the tool's form is here too (once the format says it: [How the format changes](chk_impl_input_format.md#how-the-format-changes)).

### An action whoever holds it

**The sections and the forms of an action work on an action of the format wherever it is kept** (`view/CheckInputAction.jsx`): they are given an *action holder*, which says how the action is read, how a patch of it is saved and where its tables are found. The input tool's own holder reads and writes a resource (`check-input/resource/*`); another one is registered by its key (`actionHolderRegister(key, make)`, found by `actionHolderOf(param)`), draws the same sections (`ActionRowSection`, `ActionIdentifySection`, `ActionRuleSection`, `ActionColumnButtons`) and opens the same forms. The plugin Table comparison does so for the action a comparison holds ([dmt_impl_plugin_table_compare.md](dmt_impl_plugin_table_compare.md)): which rows are checked, how a row finds its row and how a column is compared are said one way, in the check and in a comparison. A section or a form of an action added here takes the holder, never the store of the input resources directly.

## Plugins

**Under *Plugins* in the side panel stand the plugins the tool holds, and a click on one shows its panel** ([Plugins](chk_impl_input.md#plugins); the mechanism in the app: [dmt_core_plugin.md](dmt_core_plugin.md#in-the-app)): `/check-input/plugin` lists them as tiles, `/check-input/plugin/query` and `/check-input/plugin/table-compare` are the panels of *Query* and *Table comparison*, each a folder of the app of its own (`src/plugins/query/`, `src/plugins/table-compare/`) with nothing of this tool in it. The tool has no code for them: the route, the path bar and the side panel follow its graph.

## Packs and Excel

- **Export a pack…** is a questionnaire of two questions (`StepDialog`): *What goes into the pack?* (every resource ticked under a search, narrowed by kind; *what they name goes with them*), then *What the pack will hold* (how many of each kind, what goes with what was chosen, what is named and not here, what is not complete yet) and its name. In the app it is written where the system's dialog says; in a browser it is downloaded.
- **Import a pack…** (the landing page, the menu of the header, or a zip dropped on the window while this tool is shown: `fileTakerRegister`) shows what it holds first: each resource with what it is to the workspace (*New here*, *The same as here*, *Here already, and different*). Only when one differs is it asked what becomes of it, as three cards (*Keep both*, chosen to start with; *Take the pack's*; *Keep mine*).
- **Excel…** asks the language of the workbook (remembered: `check-input.excelLanguage`).

## In the Migration check

**A pack of the input tool is read from the pages of the Migration check** (`view/CheckInputImport.jsx`): *From an input pack…* on the page of the plans, *Add actions from an input pack…* in the ⋯ of a plan, or a pack dropped on the window there. What it holds is shown, then one of two things is chosen (`ChoiceCards`): **New plans** (the plans of the pack ticked) or **Actions into a plan here** (the plan, the database parameter each side is assumed to be in, the actions ticked). What was left out or decided on the way is listed when it is done (*Imported, with notes*), and the plan opened.

## Tests and checking

`app/frontend/tests/check-input.test.mjs`; `tests/principle.test.mjs` holds its pages to the principles of the app as every page. Its look is checked in a browser against a scratch backend whose data folder is a scratch one (`DMT_DATA_DIR`; the input workspace is then beside it), `?target=migrationcheck-input` for the executable of the tool alone; an example added to the input workspace (`example/add` with its root as `project`) gives it databases to find tables in.
