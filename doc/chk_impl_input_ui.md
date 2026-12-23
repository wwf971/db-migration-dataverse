<!-- The tool Migration check input in the app: kept simple on purpose. Its landing page, the list of a kind, the page of each resource (a plan, an action, a scope, an option set mapping) and the forms it is changed in, a table found by words, Export and Import on every page, the panels a pack is written and read in (things chosen out of a tree into an ordered list), the panel managing everything the tool holds, a resource as Excel; what it reuses of the Migration check. The tool: chk_impl_input.md. The modes of the app: dmt_impl_ui.md#modes. A plan kept in versions: its page, the line of its version, the button opening the panel of its versions (each, its alias, Save as a new version, one read, any two compared by action or as lines), the pages of the actions it holds. Parent document: chk_impl_input.md -->

# Migration check input in the App: Design

**The tool Migration check input** ([chk_impl_input.md](chk_impl_input.md)) is the one tool of [the input mode](dmt_impl_ui.md#modes), with the root `/check-input`; it is the input mode of `DbMigrationTool` and `MigrationCheck`, chosen in the strip at the left of the window (no executable of its own). **It is kept simple on purpose**: the people using it did not build it, and write a few kinds of things. A kind is a list; a resource is a page of a few sections; each section is changed in a form of its own and saved at once. No canvas, no execution; versions for a plan alone, a button away from its page.

```text
app/frontend/src/
  view/CheckInput.jsx            the route, the landing page, the list of a kind, removing
  view/CheckInputPiece.jsx       what every page shares: the name of a resource, what it lacks, its buttons, a table found by words
  view/CheckInputAction.jsx      an action: its page and its forms
  view/CheckInputVersionedPlan.jsx   a plan kept in versions: its page, the panel of its versions
  view/CheckInputPlan.jsx        a single plan; the forms of its basics, options and scopes, which serve both
  view/CheckInputScope.jsx       a scope
  view/CheckInputChoiceMap.jsx   an option set mapping
  view/CheckInputPack.jsx        the panels a pack is written and read in, a resource as Excel
  view/CheckInputManage.jsx      the panel managing everything the tool holds
  view/check-input-entry.js      everything it holds as entries: their tree, what is done to one (nothing drawn)
  view/check-input-data.js       its words, and the adapters between the format and the forms it reuses
  view/check-input-act.js        what its buttons do: every one an api, then everything read again
  view/CheckInputImport.jsx      in the Migration check: a pack of the input tool read there
  view/VersionCompare.jsx        two versions of a plan compared (shared with the Migration check and the migration plan)
  i18n-ja-check-input.js         its Japanese (i18n-ja-version.js: that of the versions and of a comparison)
```

It is built of what the app has: the header line, the path bar and the side panel are drawn from its graph ([As resources](chk_impl_input.md#as-resources)) with no code of their own; its pages are the kit's (`Page`, `Section`, `FactTile`, `DataTable`, `ReorderTable`, `ItemGallery`, `FormDialog`, `StepDialog`, `NameTickList`, `TreeView`, `TreePick`).

## Pages

| path | what its page shows |
| --- | --- |
| `/check-input` | **the landing page**: *Manage…*, *Import…*, *Export…*; the kinds as tiles alike (a plan kept in versions first, then a single plan; what each is, how many, how many not complete, *New*); where tables are found (the databases of the input workspace, *Import a database or a connection…*); where everything is kept (the folder) |
| `/check-input/{kind}` | the resources of a kind, as icons or a list (`ItemGallery`, remembered: uiState `check-input-list.mode`), in the order a person gave them: name, what it holds, what is to put right, what names it, when it changed; ⋯ of a row: *Duplicate*, *Remove…*. *New* makes one at once and opens it (a scope is asked what it is a set of first); *Import…*; *Export…* (every one of the kind in the pack to start with) |
| `/check-input/versioned-plan/{id}` | **a plan kept in versions**: under its title **the version read** (the latest: *being written*, every change goes into it, or *kept as it is*, the next change makes the next one; a click opens its versions), at the top right **Versions (n)**, the button opening [the panel of its versions](#the-versions-of-a-plan); **Basics**, **Actions** (the actions it holds, in the order they run, dragged into place; *New action in this plan* makes one at once and opens it, *Copy actions in…* ticks actions written alone to copy; a row taken out is gone from the latest version, the versions before keep it), **Scopes** |
| `/check-input/versioned-plan/{id}/action/{action}` | **an action it holds**: the page of an action (its sections and forms through the holder of a plan's action: [An action whoever holds it](#an-action-whoever-holds-it)), saying which plan holds it and which version a change goes into; *The plan*, ⋯ (*Copy out as a check action of its own*, *Take it out of the plan*) |
| `/check-input/plan/{id}` | **a single plan**: **Basics** (its two sides as tiles alike, its options), **Actions** (in the order they run, dragged into place: `ReorderTable`; *Add actions…* ticks actions there, *New action in this plan* makes one and opens it; a row taken out stays an action), **Scopes** |
| `/check-input/action/{id}` | as the sheet of an action reads: **Basics** (its two tables as tiles, what it checks), **Rows checked** (a tile a side), **How a row finds its row**, **Column rules** (every rule, then the columns of the source without one; found by words; a click opens the rule) |
| `/check-input/scope/{id}` | its items (typed, or ticked among the names of a database), its groups |
| `/check-input/choice-map/{id}` | its two option sets as tiles, what a value it lacks does, its pairs |

Every page of a resource has *Excel…*, *Export…* (the panel preparing a pack, the resource in it to start with and the pack named after it) and ⋯ (*Duplicate*, *Remove…*: asked first, saying what names it), its name changed by the pencil beside it, and **what it still lacks under the title of the section it is about** (`ProblemLines`: an error in red, a thing to look at in amber), worded by its code (`problemText`).

## The versions of a plan

**A plan kept in versions has one more button, at the top right of its page: *Versions (n)*. It opens one panel for its history** (`CheckInputVersions` of `view/CheckInputVersionedPlan.jsx`, a large `DetailDialog` of one height), in two modes switched at its top right (`PageModeSwitch`, remembered: uiState `version-panel.mode`):

- **Versions**: first **the latest**, said *being written* (every change goes into it) with **Save as a new version** and two fields of what is said of it, its alias and what it is (a draft until saved: [Draft until saved](dmt_core_principle.md#leading-a-person)), or said *kept as it is* (the next change makes the next version); then **every version, the latest first** (`DataTable`): its number, **its alias typed in its place** (`AliasCell` of `view/VersionCompare.jsx`: the pencil, Enter keeps it, Escape puts it back; a version kept takes one too), when it was last written, its state (*being written*, *kept as it is*: the lock), how many actions it holds, its note; on its row **Read the version** (its text as the format writes it, read only, under the table: `CodeEditor`) and **With the one before** (the comparison of the two). Nothing else: no checkout, no version removed, nothing written into a version before the latest.
- **Compare**: **any two versions** (*Compared from*, *Compared to*: by number and alias; the one before the latest and the latest to start with), shown **by action** or **as lines** (remembered: uiState `version-compare.view`), either **side by side** (the version before at the left, the one after at the right, row by row: the default) **or in one column** as git prints a change (the second switch beside the first, remembered: uiState `version-compare.layout`), what was found counted in chips above (actions modified, added, taken out, moved, of spacing alone, unchanged; changes of the plan itself):
  - **by action** (`VersionComparePane`): a table of the pairs, *the plan itself* (its name, sides, options, scopes) first, then each action of either version matched to its own in the other (by its id; by its two tables, another id; by what it says), its state (*Unchanged*, *Spacing alone*, *Modified*, *Added*, *Taken out*; *Moved*) and how it was matched; the pair chosen (the first modified to start with) shows **what changed of it, key by key** under the table, its title kept in sight, **drawn as the lines are** (`ChangeColumns`, on `DiffColumns` of the kit): each change headed by where it is (its path in words: *column rules › new_street › compared*) and what happened to it (*Modified*, *Added*, *Taken out*, *Order changed*), then the value in the version before at the left (red) and in the version after at the right (green), a key added with nothing at the left and one taken out with nothing at the right (hatched); in one column, the value before above the value after; the words of a text changed tinted where they changed, a difference of spacing alone drawn grey with its spaces visible and said *Spacing alone*;
  - **as lines** (`TextDiff` of the kit): the texts of the two as git shows a change, around the changes or every line (*Lines shown*), a line of spacing alone grey with its spaces visible. Side by side, each version numbered on its side and named over it (kept in sight while the lines scroll), a line taken out beside the line put in for it (the one whose words mostly stayed, its changes tinted; else a line with words beside a line with words, an empty line beside an empty line: `splitRowList` of the kit), a side with nothing for a row hatched; in one column, as git prints it, both numbers on each line.

**The same comparison serves the plans of the Migration check and the migration plans**: their panel of versions (`PlanVersions` of `view/CheckPlanVersion.jsx`, shared by both kinds through `plan-kind.js`) has the same two modes, an alias typed on each version's row, *With the one before* beside *Read* and *Check out*, and compares by action (a migration plan: by table map) or as lines; there a plan's changes not saved are a version to compare too (*with its changes not saved*). Its words are those of `i18n-ja-version.js`.

## How things are made and changed

- **Made at once, with no form** ([Leading a person](dmt_core_principle.md#leading-a-person)): a default name, its page shown (a plan of either kind: *Migration check plan n*, the kind says whether it is a single one). An action stays unnamed and is shown by its two tables. *New migration check plan* makes a plan kept in versions; a single plan is made from its own list (*New single plan*).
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

**The sections and the forms of an action work on an action of the format wherever it is kept** (`view/CheckInputAction.jsx`): they are given an *action holder*, which says how the action is read, how a patch of it is saved and where its tables are found. The input tool's own holder reads and writes a resource (`check-input/resource/*`); **the holder of an action a versioned plan holds** (key `versioned-plan`) reads and writes it in the latest version of the plan (`check-input/versioned-plan/action/*`) with the conveniences of the tool's own; another one is registered by its key (`actionHolderRegister(key, make)`, found by `actionHolderOf(param)`), draws the same sections (`ActionRowSection`, `ActionIdentifySection`, `ActionRuleSection`, `ActionColumnButtons`) and opens the same forms. The plugin Table comparison does so for the action a comparison holds ([dmt_impl_plugin_table_compare.md](dmt_impl_plugin_table_compare.md)): which rows are checked, how a row finds its row and how a column is compared are said one way, in the check and in a comparison. A section or a form of an action added here takes the holder, never the store of the input resources directly.

## Plugins

**Under *Plugins* in the side panel stand the plugins the tool holds, and a click on one shows its panel** ([Plugins](chk_impl_input.md#plugins); the mechanism in the app: [dmt_core_plugin.md](dmt_core_plugin.md#in-the-app)): `/check-input/plugin` lists them as tiles, `/check-input/plugin/query` and `/check-input/plugin/table-compare` are the panels of *Query* and *Table comparison*, each a folder of the app of its own (`src/plugins/query/`, `src/plugins/table-compare/`) with nothing of this tool in it. The tool has no code for them: the route, the path bar and the side panel follow its graph.

## Export and Import, everywhere

**Whatever the tool holds can be handed on as a file, and its page says so with a button: *Export…* on the page of a thing, *Import…* on the page of its kind** ([Leading a person](dmt_core_principle.md#leading-a-person), *What is handed on says so on its page*). Never only an entry of a menu.

| page | *Export…* | *Import…* |
| --- | --- | --- |
| the landing page | everything to choose from, nothing chosen yet | a file chosen |
| the list of a kind (`/check-input/{kind}`) | every resource of the kind chosen to start with | a file chosen |
| a resource of the tool | that resource, with what it names | |
| *Connections*, *Connection pools*, *Databases* (the pages every tool has for them) | every one of the kind chosen | a file chosen |
| a connection, a pool, a database, a scope of a database | that resource | |
| a plugin (*Query*, *Table comparison*) | | a file chosen |
| a query, a comparison | that thing | |

- **Every *Export…* opens the one panel preparing a pack**, with what the page is of in the pack to start with and, for one thing, the pack named after it. The pages of the base resources are shared with every tool and know nothing of packs: their button is `ResourceExportButton` of `file/FileAction.jsx`, and this tool says what it does while it is shown (`exportOpenerRegister`: its panel, its tree); in another tool the same button opens the main mode's panel, the same panel over that workspace ([dmt_impl_pack.md](dmt_impl_pack.md#the-panels)). The pages of a plugin ask their `ctx` (`itemExport`, `itemImport`: `pluginHostActRegister`), so a plugin knows nothing of packs either.
- **Every *Import…* takes a file and reads it in the panel reading a pack**: a pack of any tool, or a file holding one thing alone (a resource of the tool, a base resource, a thing of a plugin: what an export as YAML files writes, read as a pack of one). A file dropped on the window does the same.

## Packs and Excel

**A pack is prepared, and read, in one panel of two panes**, the one every tool has (`file/PackDialog.jsx` given `INPUT_PACK` of `view/check-input-act.js`; [dmt_impl_pack.md](dmt_impl_pack.md#the-panels)): on the left what there is, as a tree whose folders are folded and opened; on the right what was chosen, in the order the person puts it, each under the name it is given there. Both panes keep one height and scroll inside; the tree is searched by its button.

- **Export…** (*Export*: a pack, or, chosen at its top, *Written as*, **the same things as YAML files of their own**: each the file a pack holds of it, in a folder chosen when exporting, under the file name its row of *The files* gives, no zip; a plan kept in versions written so is the plan file the Migration check execution tool reads, a connection its connection file: [YAML files instead of a pack](dmt_impl_pack.md#yaml-files-instead-of-a-pack)): on the left **everything the tool holds, as the tree of the side panel** (`check-input/entry/tree`: the kinds of the tool, the connections, pools and databases, the scopes of databases, the things of the plugins); on the right **what goes into the pack**. A thing is ticked (a folder ticks everything under it); ticking it ticks what it names too, unless the box under the panes is cleared. A row of the right is **dragged to another place**, **named for the pack** (its pencil, F2: the name it has here stays said beside it, and nothing here changes), and taken out by its cross. What is in the pack to start with is what the page that asked is of; **the name of the pack is a field, filled in with that thing's name** and typed over. Under the panes: the box ticking what a thing names, **the box *Lock the pack*** (never changed again, only copied unlocked: [A locked pack](dmt_impl_pack.md#a-locked-pack)), what the things in the pack name that is not in it (with *Add them*), and what is not complete yet and written as it is. In the app the pack is written where the system's dialog says; in a browser it is downloaded.
- **Import…** (*Import a pack*; also a pack dropped on the window, or the menu of the header: `fileTakerRegister`): the pack said first, and a locked one's lock (*Make an unlocked copy…* beside it), or **the red warning of a locked pack changed since it was locked**; on the left **what the pack holds, a folder a kind, each thing said against the workspace** (*New here*, *The same as here*, *Here already, and different*); on the right **what is taken in**, renamed in its place when it should be called otherwise here. What is new, or here and different, is chosen to start with; what is the same cannot be chosen, and what cannot be taken says why under the pointer. **Only what is on the right is written.** When something chosen is here already and differs, what becomes of the one here is asked as two cards (*Keep both*, chosen to start with; *Take the pack's*); keeping the one here alone is taking the thing out of the right. A database, a connection or a pool here is never replaced: it is said, and taken in beside. What the import said on its way is listed when it is done (*Imported, with notes*).
- **Excel…** asks the language of the workbook (remembered: `check-input.excelLanguage`).

## Managing everything

**Everything the tool holds is managed in one panel: the tree of the side panel, compact and whole** (*Manage…* on the landing page, *Manage resources…* in the menu of the header; `view/CheckInputManage.jsx`). It is the tree the panel preparing a pack shows on its left (`TreeView` with its boxes, over the same entries), with what the side panel only shows done from it:

| | |
| --- | --- |
| made | the **+** of a kind (also a right click on it, or on the empty space): a resource of the tool, a query, a comparison is made at once and **named in its place**; a connection, a pool, a database, a scope opens the form of its kind |
| named | its pencil, F2, its menu: typed in its place (`resource/rename`) |
| put in order | **dragged to another place among those of its kind**: the resources of the tool (`check-input/resource/move`), the connections and the databases (their own `move`); a kind that keeps no order is not dragged |
| removed | its bin, or several **ticked** and *Remove {count}…*: asked first, each removed by the api of its kind, one refused said with why and the others removed all the same |
| put into a pack | several ticked and *Export {count}…*, or *Export…* of its menu: the panel preparing a pack, with them in it |
| opened | *Open its page* of its menu |

A click on a row ticks it; a folder ticks everything under it. The panel reads the tree again after everything it does.

## In the Migration check

**A pack of the input tool is read from the pages of the Migration check** (`view/CheckInputImport.jsx`): *From an input pack…* on the page of the plans, *Add actions from an input pack…* in the ⋯ of a plan, or a pack dropped on the window there. The two entries first say what an input pack is and who writes one (`check-input-pack-ask`): the file is asked for by the button of that dialog, never by the entry itself. What it holds is shown; **the databases and connections it carries are ticked to be taken in with the rest** (those this workspace lacks, to start with; a thing of a plugin is said not taken), then one of two things is chosen (`ChoiceCards`): **New plans** (the plans of the pack ticked) or **Actions into a plan here** (the plan, the database parameter each side is assumed to be in, the actions ticked). A pack holding no plan and no action is its base resources alone. What was left out or decided on the way is listed when it is done (*Imported, with notes*), and the plan opened.

## Tests and checking

`app/frontend/tests/check-input.test.mjs` (its entries too: `check-input-entry.js`); `tests/tree.test.mjs` holds what `TreePick` works out of its tree; `tests/principle.test.mjs` holds its pages to the principles of the app as every page. Its look is checked in a browser against a scratch backend whose data folder is a scratch one (`DMT_DATA_DIR`; the input workspace is then beside it), `?target=migrationcheck-input` for the executable of the tool alone; an example added to the input workspace (`example/add` with its root as `project`) gives it databases to find tables in, and a plan in three versions to compare (*first draft*, *after review*, the latest).
