<!-- The Electron app: its start, its shell, its tools, the path system and the diagrams its pages are made of, its look. Parent document: dmt_impl.md -->

# The App: Design

The app is a client of the http transport ([Transports](dmt_impl_api.md#transports)), like any other: it adds no logic of the migration. Its renderer is a page a browser opens as well.

**Before writing new UI, check whether a general-purpose component already does it.** The general components are react-comp-misc's Material UI kit, shared by every app beside this repository; its own table, for any app, is `@react-comp-misc/mui/README.md#which-component`. What you need here → the component(s) to use (in the kit, `@wwf971/react-comp-misc/mui`, unless said otherwise: the rest are this app's own; each is described in [Pieces](#pieces)):

- the page of a resource and its parts → `Page`, `Section`, `PartCard`, `CardColumns` (cards in columns); the head of a page or a pane heading itself, kept in sight while it scrolls → `StickyHead` (`Page` has it: [dmt_core_principle.md](dmt_core_principle.md#the-app), *The head stays*)
- rows in columns, with resizable column widths → `DataTable`; rows a person puts in order → `ReorderTable`
- **rows of one table held against rows of another, side by side** (the rows of a check that are not the same: the source at the left, the rows of the target it found at the right, lines between) → `PairedTables` of `src/shared/PairedTables.jsx`: **this repository's own, not the kit's** (the user's choice), shared by the app and the Migration check execution tool (its vite alias `@dmt-shared`); what goes with what, what is marked and every word are the caller's ([chk_impl_ui.md](chk_impl_ui.md#side-by-side)); a group says how its line is drawn (its tone, `lineWidth`, `isDashed`), so the same tables draw one row whole transposed, a row of each table per column and a line per pair ([A row whole](chk_impl_ui.md#a-row-whole))
- **a page of a resource shown as a canvas or as its sections** (a database, a migration plan, a migration check plan) → `PageModeSwitch` with `pageModeListOf` at the top right, the mode remembered ([A page in two modes](#a-page-in-two-modes))
- **words bold while chosen, current or shown** (a row, a tab, a segment, a chip, a step) → `SteadyText` (`isBold`): as wide either way, so nothing after them moves. **Never a `fontWeight` chosen by a condition** ([Words that turn bold](#words-that-turn-bold))
- **something wider than its place that scrolls sideways** (a long line of code, a wide diagram) → `SidewaysScroll`: its scrollbar stays at the bottom of the view around it (`DataTable` has it already). **Never a box of `overflowX: 'auto'` of its own** ([Scrolling sideways](#scrolling-sideways))
- **something made through choices that decide what comes next** (what kind, one or several, from where) → `StepDialog` of `components/StepDialog.jsx`: a questionnaire, one question a step, the steps as segments at its top; a question of a few answers → `ChoiceCards` ([dmt_core_principle.md](dmt_core_principle.md#leading-a-person))
- a form to create or edit something → `FormDialog` with `NameField`, `SelectField` (**a list of many things is searched where it opens**), `CheckList`, `FolderField`, `FormStack` ([The forms](#the-forms))
- a number typed, stepped or dragged sideways → `NumberField` (**never a TextField of type number**: [Numbers](#numbers))
- a list searched by words typed → `SearchField` over it, the words read by `wordListOf` of `name-match.js`
- the few basic things of something, alike, some of them opening what changes them → `FactTileGrid`, `FactTile` (`isWide`: one standing over the whole row)
- a popup showing details (a table, an option set, a version) → `DetailDialog`; **a resource read whole in a popup** (a version of it, what an execution froze) → `DetailDialog` `isLarge`, nearly as large as the window
- **many things of one kind shown as icons or as a list**, as a file manager shows files (the migration plans, the migration check plans) → `ItemGallery` of `components/ItemGallery.jsx`, the switch `PageModeSwitch` with `viewModeListOf()`, the mode remembered ([Icons or a list](#icons-or-a-list))
- **a resource read as a document**, read only (a migration check plan, a version of it, the plan an execution froze) → `DocumentSheet`, `DocumentSection`, `DocumentPart` of `components/DocumentSheet.jsx` ([A resource read as a document](#a-resource-read-as-a-document))
- naming a resource anywhere (a cell, a card, a sentence) → `ResourceLink`, `ResourceLinkList`, `ResourceIcon` (`isPlain`: its icon alone in its tone, as a row of a file tree draws it), `NameCell`; renaming it → `RenameButton`
- **a resource as a file**: written, read as a copy, opened where it is → the actions of `src/file/file-act.js` (`resourceExport`, `fileImport`, `fileOpen`, `fileSave`, …), the dialogs of `file/FileDialog.jsx` (`file-export`, `file-import`, `file-discard`, `file-close`), never a dialog of a page's own ([Resource files](#resource-files))
- a state, label/value pairs, progress, an empty place → `StatusChip`, `KeyValue`, `Bar`, `Empty`; a progress or a count that grows, in a cell of a table, without changing the width of its column → `CellFill`, `countPad`, a column's `widthSample` ([Columns that keep their width](#columns-that-keep-their-width))
- a button running an action → `ActionButton`, **greyed out with its reason** (`disabledWhy`: said under the pointer and to a screen reader; any other control: `WhyDisabled` around it); several actions behind one icon → `ActionMenu` (`isNarrow`: the caret of the other ways to run the button before it; `isLabelShown`: its words beside the icon, among other small buttons; `disabledWhy`: greyed out, why); the buttons in the rows of a table → `RowActions`
- many things of one kind, each with a state (tasks, connections) → `BlockMap`, with the domain in `src/blockmap/block-data.js` ([Block maps](#block-maps))
- two panes with an edge the reader drags → `PanelSplit` ([Resizable panes](#resizable-panes))
- folders and what they hold (searched, renamed, reordered by dragging) → `TreeView` ([Trees](#trees)). **This is the compact tree**: what a person calls *compact*, *a more compact tree view* or *the file tree style* is it, not an `IconTree` of smaller nodes (the styles of a tree: `@react-doc-apps/AGENTS.md`)
- things in a hierarchy drawn as marks joined by lines, folded on their forks (the side panel) → `IconTree`, which can hold a `TreeView` as one of its items ([Icon trees](#icon-trees))
- lines a reader picks and copies (a log, hints) → `LogList`; a text put on the clipboard → `textCopy`
- small badges saying what a thing is besides its state (*not critical* on a warning) → `TagList`, with a registry of the tags ([Tags](#tags))
- code written or read (SQL, XML, C#) → `CodeEditor`
- **two versions of something compared** → the kit's `TextDiff` (lines as git shows a change, side by side or in one column: `layout`), `DiffColumns` (anything else of two versions drawn as the lines are: rows of two sides under heads), `DiffPieces` (a value changed, its pieces), drawing what the backend compared (`dmt/util/doc_diff.py`); **two versions of a plan** → `VersionComparePane` of `src/view/VersionCompare.jsx` (by action or as lines, side by side to start with or in one column, a difference of spacing alone said apart), with `AliasCell` (the alias of a version typed in its place): [Two versions compared](dmt_core_plan.md#two-versions-compared)
- **a view that draws tables (or option sets alone), narrowed by a scope** → `ScopeViewChip` and `useScopeSelect` of `src/scope/ScopeViewChip.jsx`, in the bar of the view; the choice remembered with `scope-view.js` ([Narrowing a view](dmt_core_scope.md#narrowing-a-view)): **every view of tables has it**
- a chip in the bar of a viewport, opening a menu or a panel → `BarChip` (`isActive` while it narrows what is drawn)
- conditions joined by AND / OR / NOT (anything saying all of, any of, not) edited and drawn → `LogicEditor`, `LogicDiagram` and the pure `logic-expr.js`, the leaves given by the caller; **never a second and/or/not tree** ([dmt_impl_logic.md](dmt_impl_logic.md))
- the steps of a value (a pipeline of operators) edited, a row filter edited, a pipeline drawn → `EtlStepEditor`, `EtlFilterEditor`, `EtlPipelineDiagram` of `src/etl/` ([dmt_impl_etl_ops.md](dmt_impl_etl_ops.md#in-the-app))
- many names as tags under a search → `NameTagSearch`, `Highlight`; many names of which some are ticked, under a search and filters → `NameTickList`
- many things chosen among many, keeping an order and a name of their own there (what goes into a pack, what is taken of one) → `TreePick`: on the left the tree of what there is, on the right what was chosen ([Trees](#trees), *Things chosen out of a tree*); a tree whose things are ticked, or have buttons on their rows → `TreeView` with `tickOf` / `actionOf`
- the scopes of a resource, a field naming a scope and its groups → `ScopeSection`, `ScopeRefField` of `src/scope/` ([dmt_core_scope.md](dmt_core_scope.md#in-the-app)); pairs of tables suggested, how likely one is, the columns left out → `TablePairList`, `SuggestScore`, `ColumnExcludeField` of `src/suggest/` ([dmt_impl_suggest.md](dmt_impl_suggest.md#in-the-app))
- a time shown → `timeShort`; a size of bytes → `sizeText` (`820 B`, `12.4 KB`, `3.2 MB`)
- the settings, a section of them opened from elsewhere → `store.dialogOpen('app-config', { section })` ([The settings](#the-settings))
- the result of a button → a message (`store.messageSend`, drawn by `MessageContent`), never an alert ([The messages](#the-messages)); an action of a button → `store.run(key, fn, success)`, whose failure is an error with its details ([Errors](#errors)); an error caught anywhere else → `store.errorNote(error, { action })`, never `noticeSet('error', error.message)`
- a diagram → `DiagramStill`, `DiagramScenes`, `DiagramPan`, `DiagramView`, `DiagramEdit` of `src/diagram/DiagramHost.jsx` ([The diagrams](#the-diagrams)); a card or arranger every diagram may use that is missing is added to the framework, not drawn in the app; one of this app's own things stays in the app (react-doc `card-diagram.md#read-this-first-no-applications-meaning-in-the-framework`)
- something remembered of how the app was left (a pane size, a fold) → `uiState.get/set` ([The store](#the-store))

When none fits, Material UI is used directly; a control used the same way a second time becomes a component here.

**Nobody starts from a project.** The app opens on the resources ([dmt_core.md](dmt_core.md)): API systems, connections and pools, databases with their canvases, migration plans, their executions and reports, diagrams. The folder they lie in (the workspace: the backend's project, [dmt_impl_project.md](dmt_impl_project.md)) is a place, not a resource: the app works in the one worked in last, or makes one in the data folder (`home/workspace`). Where its resources are kept (its data folders: your data, and the example data while there is one) and another workspace are a section of the settings ([The settings](#the-settings)).

```text
┌ header line: ▣ ◧ ← → ↑ ( Overview › Databases › Legacy ›3 ) ──────────── + ⟳ ⋯ ● ┬ ─ ▢ ✕ ┐
├ side panel ─────────┬──────────────────────────────────────────────────────────────┤
│ ◯ Overview         │ the page of the resource the path names                      │
│ ◯ Databases        │                                                              │
│ └─◉ Legacy             │                                                              │
│     ┆ uses          │                                                              │
│     ├┄◯ connection │                                                              │
│     ┆ used by       │                                                              │
│     └┄◯ plan       │                                                              │
└─────────────────────┴──────────────────────────────────────────────────────────────┘
```

```text
db-migration/app/
  package.json          every library is a dev dependency: vite bundles the renderer, the main process
                        needs none, so a packaged app carries no node_modules
  electron/main.js      shows the small window of the start at once, the main window when its page is
                        ready; beside them finds a python (or takes the one it remembers) and starts
                        dmt serve; keeps the data folder (#the-data-folder)
  electron/preload.js   window.dmtApp: backend(), status(), onStatus(), ready(), folderPick(), pathOpen(), platform, target
  electron/app-target.js   which build target the process is (dmt_impl_build.md#build-targets)
  app-target.yaml       the build targets: the executables the app is built into, and the tools each holds
  icon/                 the icons, a folder per target and per version (#the-icon)
  frontend/             the renderer: React, Material UI, mobx, vite (base ./, so dist/ opens from file://)
    splash.html         the small window of the start: the icon, the name, the status (#the-start)
    index.html          the app; in a browser, with the same cover until it is ready
    (the theme)         react-comp-misc mui/theme.js: the look of react-doc in Material UI (#look)
    src/api.js          apiCall(name, param): POST {backend}/api/{name} with X-Dmt-Token
    src/target.js       the build target the page runs as: its name, its icon, its tools
    src/tool.js         the tools of the app, each with its root in the path system (#the-tools)
    src/resource.js     the kinds of resources (icon, tone), paths, the graph of a project
    src/store.js        AppStore: the workspace, its graph and lists, the path and its history, the dialog
    src/sql2fetchxml-store.js   the state of the tool SQL to FetchXML: the text written, its translation (a FetchXML query, or a C# program)
    src/etl/            the ETL operators in the app: the step editor, the filter editor, a pipeline drawn
                        (dmt_impl_etl_ops.md#in-the-app)
    src/scope/          the scopes of a holder: their section, the page of one, its forms, the field naming
                        one with its groups (dmt_core_scope.md#in-the-app)
    src/suggest/        what the tool suggests, shown: pairs of tables, how likely, the columns left out
                        (dmt_impl_suggest.md#in-the-app)
    src/kit-host.js     what the shared UI takes of this app: the general components are react-comp-misc's
                        Material UI kit (@wwf971/react-comp-misc/mui: dialogs, fields, DataTable, name tags,
                        block maps, #pieces), given this app's words, store and diagrams here
    src/diagram/        the card diagram framework of react-doc drawn in the app (#the-diagrams)
    src/graph/          the diagrams of the resources: the overview (graph-diagram.js), the side panel
                        (side-diagram.js) (#the-resource-graph); the scenes of a migration plan (its board
                        mig-plan-board.js, its table maps mig-map-scenes.js, how it runs mig-plan-scenes.js),
                        of a migration check plan, of a database (database-scenes.js: its overview)
    src/blockmap/       domain data for block maps: execution tasks and pool connections (#block-maps)
    src/i18n.js, i18n-ja.js   the languages (#languages)
    src/view/           Header, Side, Overview, Message, Api, Pool, Database (its two modes),
                        DatabaseOverview (#the-overview-of-a-database), Connection, ConnectionTree (the
                        accounts and the pools of the side panel), Canvas, AppConfigDialog (the settings), InstanceCover
                        (one window writes),
                        MigPlan, MigPlanCanvas, MigPlanDialog (a migration plan: its list, its two modes,
                        its forms; dmt_core_mig_plan.md#in-the-app), MigExec, MigReport (a migration
                        execution, its report), Dialog, Sql2FetchXml, Sql2FetchXmlDialog, Check, CheckPlan,
                        CheckPlanDialog, CheckExec, CheckReport, CheckReceipt (chk_impl_ui.md); what both
                        kinds of plan share, given their kind (plan-kind.js): CheckPlanVersion (the version
                        bar), CheckPlanDepend, CheckPlanTable
  script-build/         run-build.js, the build targets read, electron-builder configs per package (dmt_impl_build.md);
                        what sends a build to the test machine stands beside the repository
```

## Principles

**What every page of the app keeps, whichever tool it belongs to, is in [dmt_core_principle.md](dmt_core_principle.md)**, the one document of the principles of the tool: [The app](dmt_core_principle.md#the-app) (what the top level shows is structure; what a reader finds again stays where it was; a line meets an item at its words, nothing of the item in its way; a scrollbar stays where the eye expects it) and [Leading a person](dmt_core_principle.md#leading-a-person) (making something is a questionnaire, one question a step; a control that cannot be used says why; a control says what it is about; the basic things of an item look basic and alike; a dialog keeps its size). A change that breaks one of them is a defect, however small. This document says how the app keeps them.

## The start

**A small window is there at once, with the icon and the name of the executable started (its [build target](dmt_impl_build.md#build-targets)); the main window is shown when its landing page is ready**, never blank and never half drawn.

```text
the main process    as soon as Electron is ready: the small window (380 x 250, no frame), then the
                    main window, not shown. The backend starts beside them, from the first line of
                    the script, not after a window
splash.html         the small window: the icon inline, the name, a thin bar, a line saying what the
                    start is doing (dmt:status). A page of its own with no script of the app, so
                    nothing delays its first paint
the main window     loads the app unseen, at full speed (no background throttling); the app asks
                    where the backend is, and is answered once it is ready
dmt:ready           the app says its landing page is drawn: the main window is shown and the small
                    one closed. A start that failed shows the main window too, with why; and after
                    30 s it is shown whatever happened
the portable file   unpacks itself before any of this runs: meanwhile it shows the icon alone
                    (portable.splashImage, icon/{version}/splash.bmp)
```

In a browser there is no small window: `index.html` draws the same cover over the page until it is ready.

**A start that fails ends.** An error nobody caught before the first window is shown in a box, and the process exits: left alive, as Electron leaves it, it would be a process with no window, holding the files of the build so that the next build could not replace them. Once a window is there, such an error is shown and the app goes on. `DMT_ERROR_OUTPUT=stderr` writes the error to the error output instead of a box, for a start nobody watches.

**Which python.** The backend needs python 3.8+ with pyyaml, requests and openpyxl (Excel export); install `backend/requirements.txt`. The python that ran it last time is remembered (`app-state.json` of the data folder) and tried as it is, so a start costs one process; when it no longer runs the backend, or the first time, the main process asks the candidates side by side: `DMT_PYTHON`, then what a machine usually has (Windows: the `py -3` launcher, `python`, `python3`; elsewhere `python3`, `python`, Homebrew's), each whether it is new enough and can import all three, and takes the first that can. When none can, the page says so in place of the resources: what was found, what each lacks, the line that installs it (`"…\python.exe" -m pip install pyyaml requests openpyxl`), and **Try again**. The backend runs with `PYTHONUTF8=1` and no window of its own, and loads its apis while the app reads its ready line.

Started from an editor whose process sets `ELECTRON_RUN_AS_NODE` (VS Code and its extensions do), Electron runs as plain node and `require('electron')` fails: unset it first.

`npm install` in `db-migration/app` (its own `node_modules`, not the hoisted workspace's: one React, one emotion), `npm run build:frontend`, then `npm start` (or `electron .`) runs the built renderer; `npm run dev` loads the vite server (`npm run dev:frontend`, port 45310). A link to the doc page (localhost) opens in a window of the app, the sign-in page of Microsoft in a small one, any other in the browser.

**In a browser**: serve the renderer (`npm run dev:frontend`), run `dmt serve --port 45300 --token T`, open `http://localhost:45310/?backend=http://127.0.0.1:45300&token=T`. This is also how its look is checked (Playwright).

## The data folder

What a new build must never replace: the projects made without naming a folder, the list of those opened last, what the app remembers ([The data folder](dmt_impl_project.md#the-data-folder) of the backend, which the app names with `DMT_DATA_DIR`).

| Run | The data folder |
| --- | --- |
| source or a build inside the repository | `{repository}/data/` (out of git): the same workspace, secrets and configuration in both modes |
| a Windows build outside the repository | `{folder of the exe}/../data`: beside the build folder, shared by multi and portable builds (`PORTABLE_EXECUTABLE_DIR` identifies the portable file's original folder) |
| a packaged app outside the repository on other platforms | `data/` in the app's own folder (`userData`) |
| `DMT_DATA_DIR` | wherever it names |

`electron/data-dir.js` locates the repository from the executable's ancestors using the source entry points, not the current working directory; source runs know their repository directly. `DMT_DATA_DIR` overrides both. An unwritable data folder stops startup with an explicit error rather than silently opening a different, empty workspace. Data is outside build output, so replacing a build cannot touch it; the copy scripts for standalone deployments only ever add to it ([Delivering a build](dmt_impl_build.md#delivering-a-build-to-a-test-machine)). Every build target works on the same data folder.

When migrating an existing checkout, close the app, copy its former `app/build/data/` (or `app/data/` for source runs) into the root `data/`, and update any `recent.yaml` project paths beneath the old folder to the new one. Keep the original as a backup; do not merge independent workspaces blindly. Verify the saved connections and canvases before removing the backup.

## The tools

**The app holds several tools, each a user interface of its own over the same backend, workspace and configuration.** One is shown at a time, and **the strip at the left edge of the window** (`view/ModeRail.jsx`) goes from one to the other, each where the reader left it: a button a tool of the executable, whatever its mode, its icon alone, its name and what it is under the pointer, the one shown marked (its ground, an edge at its left).

| tool (`src/tool.js`) | root | what it is |
| --- | --- | --- |
| `migration` | `/` | the resources of a migration: everything else this document describes |
| `check` | `/check` | Migration check: whether the rows of a source table are in a target table, and the same; migration check plans, their executions and their reports ([chk_impl_ui.md](chk_impl_ui.md)) |
| `sql2fetchxml` | `/sql2fetchxml` | a SELECT statement written as a FetchXML query, T-SQL beyond one query written as a C# program, and the queries kept ([s2f_impl.md](s2f_impl_ui.md)) |
| `check-input` | `/check-input` | Migration check input: what a migration check runs, written by the people who know the tables and sent as a pack ([chk_impl_input_ui.md](chk_impl_input_ui.md)). **Of a mode of its own** ([Modes](#modes)) |

- **A tool is a root of the path system.** Its resources are a graph of its own, in the one form of `project/graph` (`GRAPH_API_BY_TOOL` of `store.js`: `project/graph`, `check/graph`, `sql2fetchxml/graph`; kept by tool in `store.graphByTool`), so the path bar, the side panel, the history and renaming work for every tool with no code of their own. The tool shown is the one the path is of (`toolOfPath`).
- **The base resources belong to every tool working on databases.** The API systems, the connections and pools, the databases with their canvases are what the migration and the migration check both stand on (`isBaseShown` of a tool): each of those tools holds them in its own graph, **at the same paths** (`/database/{id}`), drawn by the same pages. So a path of a base resource says nothing of a tool: it is shown in the tool the reader is in, else in the first that shows them (`toolShownOf`), and going to a database from a migration check plan stays in the migration check. A tool that does not work on databases (SQL to FetchXML) holds none.
- **Which tools an executable holds is its build target's to say** ([Build targets](dmt_impl_build.md#build-targets)): `DbMigrationTool` holds all of them, `MigrationCheck` the migration check and its input tool, `Sql2FetchXml` the SQL tool alone (the input tool is no executable of its own: the input mode of the first two); an executable showing one tool shows no strip. A tool looks and works the same in any of them.
- **A tool reads only its own resources**: an executable holding the SQL tool alone asks nothing of the migration, and one holding the migration check alone reads its graph, the base lists and the migration plans (a migration check plan may take its rules from one), never the executions of a migration (`store.refresh`).
- A new tool: an entry of `TOOL` with its root (and its mode, when it is not of the main one), a graph of its resources from the backend, its pages under that root (`App.jsx`), what **+** of the header makes in it (`NEW_LIST_BY_TOOL` of `Header.jsx`), its overview when it has one (`OVERVIEW_BY_TOOL` of `graph/graph-diagram.js`: the kinds of its columns, what its dashed nodes make), and its name among the tools a target may hold (`script-build/app-target.js`).

## Modes

**A mode is a workspace of its own, with the tools working in it** (`MODE` of `src/tool.js`). The app is in one mode at a time; everything it shows is of that mode's workspace.

| mode | its workspace | its tools |
| --- | --- | --- |
| `main` | the workspace of the data folder (`home/workspace`: [The data folder](#the-data-folder)) | the tools that run something: `migration`, `check`, `sql2fetchxml` |
| `input` | **the input workspace**, a folder of its own beside the data folder (`check-input/workspace`: [chk_impl_input.md](chk_impl_input.md#the-input-workspace)) | `check-input` |

- **The two exchange files and nothing else.** Nothing of one mode is shown in the other; the backend refuses an api of the input resources on a workspace of the tools, and the reverse ([chk_impl_input.md](chk_impl_input.md#the-input-workspace)).
- **A mode has no switch of its own: choosing a tool goes to its mode.** The strip at the left edge of the window, left of the side panel (`view/ModeRail.jsx`, as an editor's bar of activities), holds the tools of every mode, a line between those of one and those of the other. Choosing a tool of the other mode reads its workspace (`store.modeGo(mode, tool)`), forgets at once what was read of the mode left, and goes where the reader left that tool (its landing page the first time). An executable of one mode asks for no workspace of the other.
- **Which mode it opens in**: the one of the tool the address names (`#/check-input/…`), else the setting `app.modeDefault` of the machine (`main`, or `input`: [dmt_impl_config.md](dmt_impl_config.md#the-settings-declared-once)), else the first it holds. The setting is of the machine, above any workspace, so it is no key of the layers: *Settings › General* shows it as a state of two (*Mode the app opens in*, `ModeDefaultSetting`) in an executable of both modes, written with `config/update` and read at the next start.
- A mode is no tool and no build target: a tool says its mode (`TOOL[id].mode`, not said: `main`), a target says its tools, and the modes an executable has follow (`modeListOf`). A new mode is an entry of `MODE` with the api answering its workspace.

## The header line

**The title bar of the window is the page's, and holds the controls of the app** instead of a title (`view/Header.jsx`). The window has no title bar of the system (`titleBarStyle: hidden`); the buttons of the window stay the system's, drawn over the right end of the line on Windows (`titleBarOverlay`, in the colors of the line, following light and dark) and at its left end on macOS. The line is what the window is dragged by; its controls are not (`-webkit-app-region`). It leaves the room of the window's buttons free, as the system reports it (`env(titlebar-area-…)`), with a floor per platform.

| | |
| --- | --- |
| left | the icon of the executable (the landing page of the tool shown), the side panel shown or hidden (remembered; its width is dragged at its right edge), back, forward, up |
| then | **the path, its root segment always at one place**: right after the controls of the left, the path growing to the right as it gets longer and its earlier segments shortened when there is no more room (the one shown keeps its name whole). It is never centered: a centered path moves its root with every change of its length, and the reader's eye loses it ([Principles](#principles): what a reader finds again stays where it was) |
| right | **+** something new of a kind (the forms), everything read again, the messages (a red dot while a thread ended in an error), **Tutorial** (a doc page outside the tool, in a dialog: [dmt_impl_tutorial.md](dmt_impl_tutorial.md)), **⋯** the menu of the app (*Data folders…* (the workspace and where its resources are kept, another workspace), *Example data…*; *Open a file as External…*, *Import a file…*, *Export {name}…* of the resource shown ([Resource files](#resource-files)); *Settings…* ([The settings](#the-settings)), *Remembered layout…*), the state of the backend, and nearest the buttons of the window the language: a button naming it, with the list of the languages under it |

Its height (40) and its colors are written twice, in `Header.jsx` and in `electron/main.js`, which draws the buttons of the window to match.

## The path system

**Every resource has a path, and the path is the route.** The paths are the backend's (`project/graph`, [The resources as a graph](dmt_impl_project.md#the-resources-as-a-graph)): `/` the overview, `/api/{id}`, `/connection`, `/connection/{id}`, `/pool/{id}`, `/database/{id}`, `/database/{id}/canvas/{id}`, `/database/{id}/scope/{id}`, `/database/{id}/order/{id}`, `/mig-plan/{id}` (its tables `/mig-plan/{id}/table/{id}`, its scopes `/mig-plan/{id}/scope/{id}`), `/mig-exec/{id}`, `/mig-exec/{id}/report`, `/mig-report/{key}`, `/diagram/{id}`. A path names a resource or the collection of a kind, and the hash of the page is the path.

The path in the middle of the header line is the bar over the scenes of a diagram (the path bar of the switch layer: `@react-doc/.../card-diagram-flexible-switch.md`), for resources: one button per segment, named by the resource; the chevron before a segment lists what stands beside it, the one after the last what stands below, with their icons and states. The history is the store's (`historyList`, `forwardList`), so back and forward are known to be possible before they are pressed. A canvas, a migration plan, a migration execution and a diagram of scenes have a path system of their own inside their page, for their scenes: the header says which resource, the bar of the viewport which scene of it. The paths of another tool stand under its root (`/check/plan/{id}`, `/check/exec/{id}/report`: [As resources](chk_impl.md#as-resources); `/sql2fetchxml/query/{id}`: [As resources](s2f_impl_query.md#as-resources)).

| path | what its page shows |
| --- | --- |
| `/` | [the overview](#the-overview), the landing page: the basic resources in blocks, the lines of what uses what |
| `/database`, `/connection`, `/pool`, `/mig-plan`, `/mig-exec`, `/mig-report`, `/diagram` | the resources of a kind (without the example when the config hides it), and the button making one |
| `/api`, `/api/{id}` | the API systems, built in: what each is, whether a driver speaks it, what the tool does through it, the databases and connections of it |
| `/database/{id}` | [the page of a database](#the-page-of-a-database) |
| `/database/{id}/canvas/{id}` | [a canvas](#canvases) |
| `/database/{id}/scope/{id}` | a scope of the database: the page of a scope ([dmt_core_scope.md](dmt_core_scope.md#in-the-app)) |
| `/database/{id}/order/{id}` | [a migration order](#the-migration-order) of its tables |
| `/connection/{id}` | where and as whom, the sign-in and the secrets (stored or missing, never shown), the options, the databases reached through it (and a new one made from here, bound to it), each a card with the button of its form; under them the activity of the connection, where a test is a [message](#the-messages). A connection of a Microsoft account is signed in from here (a dialog shows the code and opens Microsoft's page, and goes on when the person is through) and its environment chosen from those the account sees ([Signing in](dmt_impl_connection.md#signing-in-with-a-microsoft-account)) |
| `/mig-plan/{id}` | its head (its state, the version bar, *Add table maps…*, *Execute…*, *Options and steps by hand…*) and [two modes](#a-page-in-two-modes): **overview**, the plan on one canvas (`MigPlanCanvas.jsx`: a block board of its source and target with their tables, its table maps, its option set mappings, how it runs, its steps by hand, what it depends on, its executions; mounted under it the scenes of its table maps, `/plan/maps`, and of how it runs, `/plan/run`: the groups by their dependencies, a batch group a heatmap, a group its actions, an action its operator nodes), edited where it is drawn; **details**, its sections (its two databases, its table maps, its tables, its option set mappings, how it runs, its steps by hand, its scopes, what it depends on, its problems, its executions). Both narrowed by a table scope of each side ([dmt_core_scope.md](dmt_core_scope.md#narrowing-a-view)); made, and its table maps added, through a questionnaire ([dmt_core_mig_plan.md](dmt_core_mig_plan.md#in-the-app)) |
| `/mig-plan/{id}/table`, `/mig-plan/{id}/table/{table}`, `/mig-plan/{id}/scope/{scope}` | the tables of the plan's own and the page of one, as those of a migration check plan (`CheckPlanTable.jsx` given the kind: [The tables of a plan](chk_impl_ui.md#the-tables-of-a-plan)); a scope of the plan's own ([dmt_core_scope.md](dmt_core_scope.md#in-the-app)) |
| `/pool`, `/pool/{id}` | the pools; a pool: the database it reaches, its workers, the executions working through it, and its connections as a [block map](#block-maps) in the state its last test found them (a block opens its connection); test all, add accounts at once |
| `/mig-exec/{id}` | its state and why; where its plan came from (*Made from*, and *The plan as frozen* read only, as a document or as its scenes); run, pause, exit; the accounts bound for the next run (a form, while no run goes); a step by hand waiting; the scenes of its frozen plan coloured by the state of each action, live while it runs (the blocks of its actions and the scenes narrowed by a table scope of each side); the counts; the conflicts and failures by table; what its runs did (the runs with what each was bound to, the log, the errors: the sections of the migration check, shared); *Export a report…* ([dmt_core_mig_exec.md](dmt_core_mig_exec.md#in-the-app)) |
| `/mig-exec/{id}/report`, `/mig-report/{key}` | **the migration execution report** (`view/MigReport.jsx`): of an execution here (kept once it is over; before, what its runs left so far), or read from a file, read only: its state, its figures, the records by table map, what was left out, what the runs did, the plan as frozen and the execution as it was when its file holds them ([dmt_core_mig_exec.md](dmt_core_mig_exec.md#its-report)) |
| `/diagram/{id}` | the diagram drawn by its format; the state of its import (found, changed, missing, not found: drawn from what it took, relinked, kept as held); what it explains. Every page of a resource shows the diagrams attached to it, folded ([dmt_core_diagram.md](dmt_core_diagram.md)) |

## The diagrams

The diagrams of the app are **the card diagram framework of react-doc's package cloud-dev-vis**, bundled from its source (`@react-doc` in `vite.config.mjs`: the checkout found by the app's configuration: `DMT_REACT_DOC`, then `reactDoc.pathCandidateList` ([where react-doc is](dmt_impl_config.md#where-react-doc-is))), not drawn again: the same cards, routes and arrangers as on a doc page, and the scenes of a database are the very ones the table maps of a migration plan draw.

```text
src/diagram/DiagramHost.jsx
  DiagramHost        what a diagram is drawn inside. The components of the framework ask the page for a
                     few services (the registry of the page's components, the state kept across mounts,
                     find in page); the app has no page and answers that there are none, which each of
                     them takes: a diagram of the app is made of the kinds of its registry alone. One
                     component it does give: the menu the framework opens (componentConfig.Menu: the
                     views of a scene, the menus of a card, the menu of a component in a card: the +
                     and the right click of a Zoom card, react-doc's DocMenu), of Material UI, to the
                     whole contract of the Menu of react-comp-misc a doc page gives (HostMenu): under an
                     element (config.anchor) or at a point (config.posOpen), entries greyed out
                     (isDisabled), the focus left to what the choice opens. A part of the contract left
                     out fails silently: a menu at a point once never opened in the apps. The other
                     components a doc page gives the diagrams it gives as a page does, from
                     react-comp-misc (@react-comp-misc, found as react-doc's own copy:
                     reactCompMiscLocate of script-build/app-config.js, DMT_REACT_COMP_MISC to say
                     another): the edit card drawn with its property editor (PropEditor: a number
                     dragged sideways, typed or stepped, as on a page), a color of one's own with its
                     color picker, the path of the edit card with its path bar. Not its editable value
                     (it imports the whole package): the text of a cell is typed with the framework's
                     own plain control to the same contract
                     (@react-doc/package/cloud-dev-vis/doc/card-diagram-impl.md#card-editing). The cells
                     are typed with the slash mode (a slash store of react-doc beside the cell store: a
                     "/" lists what a cell may hold, an icon among the words of a label). The bare name
                     @wwf971/react-comp-misc (a module of react-doc importing the package) is that copy
                     too, never one found only through a workspace above the checkouts
                     What the boundary of a registered component asks of a page is answered too, for a
                     card holding a component (@react-doc/.../card-diagram-impl.md#a-component-in-a-card):
                     an event router and a cell store of react-doc, no config, no environment, no
                     document (docStore stays null: the framework reads it as no page). The components
                     a card may hold are the app's to give: services.compById and services.compRegistry
                     (none in this app)
  DiagramStill       a diagram without a canvas (DiagramStatic of the framework): the side panel. As large as what it draws; with isFit, scaled down to its place
  DiagramScenes      many scenes in one viewport with their path bar (SwitchViewport): a canvas made by a
                     scan, a migration plan, a migration check plan, the overview of a database. The button at the end of
                     its bar opens the same scenes as large as the window (DiagramScenesWindow), at the
                     scene shown. barTrailing: what the bar holds before its own buttons; given as a
                     function of the store of a viewport, each viewport (the page's, the window's) has
                     its own, of the scene it shows
  DiagramPan         the scenes of a provider on a canvas filling its place, with no path bar: a page that
                     is a diagram, whose own controls switch its views (the overview)
  DiagramView        one diagram on a canvas a reader pans and zooms: what a person drew, only looked at
  DiagramEdit        one diagram in the visual editor of the framework (DiagramVisualEdit, as a block of a
                     doc page has it in its edit mode): a canvas of a person. The bar of the editor (unsaved
                     or not, undo, redo, add, arrange, save, cancel) goes where the page says, its header
  DiagramScenesDoc   a document of scenes (sceneList, mountList) drawn as a block of a doc page draws it
  DiagramScenesEdit  the same document in the visual editor of the framework, the tab Scenes docked under
                     the canvas
  diagramRegistry    the kinds a diagram of the app may draw: the base series, Dataverse, scenes
src/diagram/diagram.css         the colors of a doc page as variables, its shared classes in their layer,
                                and under a diagram alone the reset a doc page has from its base styles
src/diagram/diagram-ui-common.jsx   what those modules import as the page's common ui: the icons; the lines of a
                                    code block (DynamicCodeBlock: drawn plain, a page's highlighter is not
                                    there) and the body of a document (DocsBody), which the component Code
                                    held by a card reaches
```

The build needs react-doc's checkout (found by the app's configuration: `DMT_REACT_DOC`, then `reactDoc.pathCandidateList` ([where react-doc is](dmt_impl_config.md#where-react-doc-is)); `app/script-build/app-config.js` reads the configuration before any backend runs) and none of its `node_modules`: every library the diagram modules import, including `unist-util-visit` for shared document parsing and the markdown and MDX libraries (`@mdx-js/mdx`, `remark*`, `fumadocs-core`…) that the create panel of a diagram reaches through react-doc's editing modules, is the app's own copy (`resolve.dedupe` of both vite configs). The common-ui alias covers imports from both the package and react-doc's shared components. The stores of the diagrams change their state outside actions, as on a doc page (`configure({ enforceActions: 'never' })`), and read whether the page is dark from a class on the document, which the app sets from the system.

**Shared with other apps.** The host is used as it is by zatelier-drawboard and oa-flow-pc, and the general components (react-comp-misc's Material UI kit, `@react-comp-misc/mui/README.md`) by every app beside the repository (`@react-doc-apps/AGENTS.md`). The host answers for a page that is not there: no asset store, no document, the config of a component, of a package and of a document empty (`valueDocGet` too: each component takes its defaults, as the component Code its view). What differs between the two is given, never imported: every piece takes `registry` (this app's by default; a viewport of scenes adds the kinds of scenes to it, `diagramSwitchRegistryOf`), `DiagramHost` takes `services` (what a doc page would answer the framework: `assetStore`, for the items a document of scenes mounts; `compById` and `compRegistry`, the components a card may hold), and so do `DiagramStill`, `DiagramView` and `DiagramEdit`, `DiagramStill` takes `heightMax` beside `isFit` (a picture of a drawing in a box of its own). `DiagramEdit` and `DiagramScenesEdit` take `featureList`, the ids of the feature layers of the registry offered in the editor (`parametric-canvas`: its tool bar over the canvas and the panel under it), none by default: a canvas made from data is not drawn on, an app whose drawings are a person's offers them all. **Entering an editor moves nothing**: `DiagramView` filling its place (`isFill`) and `DiagramEdit` are drawn at one height and under one source store, so they share the camera remembered under their `viewKey` (the framework keeps a camera under the source store of the page; the host makes one per `compRegistry`, never one per host, or the editor would open fitted); `DiagramScenesDoc` hands its store (`onStore`: where the reader is), opens where it is told (`at`), and offers at a right-click what the app says can be done with a thing of a scene (`commandListGet(path, target)`: the host's commands of the switch layer, `@react-doc/package/cloud-dev-vis/doc/card-diagram-flexible-switch.md#commands`) and takes a link of a card that names no scene when the app wrote it (`linkOpen(link)`: true when taken; `#links-that-leave-the-viewport` there: a mark of a run choosing its rows in oa-flow-pc), `DiagramScenesEdit` opens at `at` and tells where the reader is (`onAt`), the camera with where its canvas stood (`origin`), so what was on the screen stays where it was in both directions. `diagram.css` makes a document of scenes fill its place, read or edited, the panel of the editor docked under the canvas.

**A viewport of scenes opens as large as the window.** The last button of its bar (after find, fit and the bounding box: `barEnd` of `SwitchViewport`) shows the same provider in a viewport of its own filling the window (`DiagramScenesWindow`, a full-screen dialog), at the scene the page showed. Its top line is a header line as the app's is (`view/window-chrome.js`: it drags the window and leaves the room of the window's buttons free), naming what the scenes are of (`title` of `DiagramScenes`), with the button back into the page; Escape does the same, and the page's viewport then shows the scene left in the large one. Every viewport of scenes of the app has it (`isWindowOffered`, on by default); a form a command opens stands over it.

**A generic node in the framework, the structure in the app.** What the framework got for the app is generic and documented there: the icon node `card-icon` with its caption, the outline arranger, the commands of a scene of the switch (a double-click on its canvas, a right-click on a thing, in the panel of the editor: `@react-doc/.../card-diagram-flexible-switch.md#commands`), the buttons of a host at the end of the bar of a viewport, a diagram without a canvas, the scenes of one database alone with the tables looked up from outside, an index of a database too large for one diagram, a canvas drawn by hand kept in step with its tables (`migrationCanvasSync`), a source of the editor's create panel and the command placing what it brings (`@react-doc/.../card-diagram-impl.md#icon-nodes`, `@react-doc/.../card-diagram-arrange.md#the-outline-arranger`, `@react-doc/.../power-platform-migration.md#one-database-alone`, `@react-doc/.../card-diagram-impl.md#sources-of-the-create-panel`). Which nodes there are, how they hang together and what a click does is the app's.

## The resource graph

`src/graph/` is the layer over the framework that fills it with data and decides the structure: pure functions from the graph of the resources (`ResourceGraph`, from `project/graph`) to a diagram. A node carries `link`, the path of its resource or `action:{kind}`; what a click does is the page's.

### The block board

**A block board is the layout of the landing pages, by its name** (`graph/block-board.js`, `blockBoardBuild`): blocks of one width, the way a page of documentation stands its sections, each headed by what it holds (its mark, its name, how many: a click opens the list of it) and listing it as a file manager lists files, a compact row each, what one holds one step in under it, *N more* past the rows it shows, dashed rows making something. The blocks stand in columns by the arranger `blocks` of the framework (`@react-doc/package/cloud-dev-vis/doc/card-diagram-arrange.md#the-blocks-arranger`), one gap between columns and between blocks, two ways:

| | how the blocks stand | lines |
| --- | --- | --- |
| **masonry** (no line) | each in the column shortest so far, the whole about twice as wide as high | none |
| **flow** (lines) | each in the column of the work: one past the blocks it uses; a block no line joins where it is lowest | from the row used, after its words, to the mark of the row using it, in a lane of the gap 40 px clear of the blocks; each gap as wide as its lanes |

**A board whose order means something says where its blocks stand**: a block given its column (`block.column`) stands there, with lines or without (the levels of a migration order, left to right, a line from each table looked up); `gridColumnCount` stands the blocks in their order row after row, as a text is read, each row as high as its tallest block, so many blocks stay as wide as a window (the same levels without their lines).

It draws the overview by kind of resource ([The overview](#the-overview)), a migration plan ([dmt_core_mig_plan.md](dmt_core_mig_plan.md#in-the-app)), a migration check plan ([chk_impl_ui.md](chk_impl_ui.md#the-scenes-of-a-plan)), a migration order ([The migration order](#the-migration-order)) and the overview of a database ([The overview of a database](#the-overview-of-a-database)); a new page listing things of several kinds is one more board, not a layout of its own. A line joins two rows of two blocks: rows of one block are joined by being in it. The view by what hangs together stands its groups in the same columns (whole columns wide), with lines routed inside each group.

### The side panel

**The tree of every resource of the tool shown, the same whatever is shown**: its landing page (the overview), the kinds (each folded or open by its reader), their resources, what each holds; the one shown is marked where it stands, with dashed lines along the right edge to what it uses and what uses it. Going anywhere moves the mark and those lines, never the tree. Its design, the principles its drawing follows (structural stability first) and what to check when changing it are a document of their own: [dmt_impl_ui_side.md](dmt_impl_ui_side.md).

### The overview

**The landing page of a tool working on databases is one canvas of every resource of it, panned and zoomed like any viewport of the framework**, with no title and no form: the diagram is the page. The migration and the migration check have the same overview over their own graphs (`Overview({ tool })`; what differs is said by `OVERVIEW_BY_TOOL`: the kinds standing in each column and what the dashed nodes make). It is one scene with two views (`view/Overview.jsx`, `DiagramPan`), switched by the buttons at its top right, where a magnifier opens the search and another button brings the camera back to where the view started (everything in sight); the zoom buttons stand at its bottom left. The view chosen is remembered.

| view | what it draws | built by |
| --- | --- | --- |
| **by what hangs together** (the first) | the resources joined by a use, **a block per group** (the connected components of the graph), **each headed by what it is about** (`groupThemeOf`: the names of its resources of the first kind of the tool's theme list, its migration plans, its migration check plans: *Migration check plan: Example check*): in a block, what is used stands at the left of what uses it (an API system, its database, the pool of it, a migration plan, its execution), each as near the height of what it is joined to as the others leave room, so the two ends of a line are close; what a resource holds stands under it, **as rows of a file manager** (compact icon nodes one step in, no line: the step says it): a database its canvases, an execution its report, **a pool its accounts**. **An account only a pool holds is that row alone, not a card of its own** (one of many of a kind for everything using it, using nothing itself: `isRowOnly`; another account of a database, in no pool, is a row under the database). The resources joined to nothing stand in a block of their own, and what can be made (a dashed row per kind) in another. **The blocks are whole columns wide, a column being as wide as a block of one column, so the columns of all the blocks line up; they are stood in columns as those of the other view** (the arranger `blocks`), each where its columns are lowest | `overviewLinkedBuild(graph, option, { isLineShown })` |
| **by kind of resource** | **a [block board](#the-block-board), a block per kind**, the way a page of documentation stands its sections: each headed by its kind (its mark filled, its name, how many: a click opens the list of the kind), listing its resources as rows of a file manager (compact icon nodes), what a resource holds one step in under it (a database its canvases, a pool its accounts, an execution its report), *N more* past 8, the dashed row making one. **The blocks are of one width, stood in columns** by the arranger `blocks` of the framework (`@react-doc/package/cloud-dev-vis/doc/card-diagram-arrange.md#the-blocks-arranger`). **Without lines, each in the column shortest so far**, one gap between columns and between blocks, as many columns as make the whole about twice as wide as high. **With lines, each kind in the column of the work**: one past the kinds it uses (`columnByUseGet`: the API systems and the connections, then the databases, then the pools, the migration plans, the migration check plans, then what is made of them), the kinds no line joins where it is lowest | `overviewDiagramBuild(graph, option, { isLineShown })` |

- **The lines are a box of the controls, *Show lines*, for both views** (remembered: uiState `overview.isLineShown`, on at first). Off, the page is the blocks alone, as tight as they go; on, the lines of what uses what are drawn, each gap as wide as its lanes. **Turning them on or off is animated**: the scene has each view with its lines and without (`linked`, `linked-lines`, `kind`, `kind-lines`), so the box goes from one view to the other, a morph of the framework: the blocks and cards move to where they now stand, the lines fade in or out. The four are built once for a graph and a language.
- A resource opens its page, a dashed node its form: the provider of the scene answers the link itself (`linkOpen`), since nothing of the overview is a scene to enter.
- **The example data is shown or hidden from the controls of the page** (*Example data* beside the views, while the workspace holds it): one click hides it in every tool, the side panel too (the config `example.isHidden`); what else can be done with it is in [the settings](#the-settings).
- **The landing page of the SQL to FetchXML tool stands its blocks with the same arranger** ([s2f_impl_ui.md](s2f_impl_ui.md)), each given its column (what a text is kept as, written as, runs on), with a wider gap between the columns for the lines between them.
- **Lines never lie on each other, nor cross a card.** In the first view the lines of a block are routed in the block before the blocks are stood (the arranger `lanes-across` of the framework, on its cards alone; a route follows its target, so it moves with its block): a line leaves what is used at its right, runs along a lane of its own in a gap, round the cards between if it skips a column, and enters the user's mark. **A line turns 20 px clear of the cards at least** (`laneMargin` of the router, measured from where the line starts when that is past its card: after the words of a card filling it), its lanes 16 px apart; each gap of a block is as wide as that needs, never narrower than the gap of the blocks, and the room left to make the block whole columns wide is shared by its gaps. One of many of a kind (the accounts of a pool, the other connections of a database) draws no line: its row says it. In the second view a line joins two rows of two kinds (a row a block cuts has none; an account of a pool is its row under the pool): out of the row of what is used **at the end of its words, however short they are** (the anchor `text`; a row facing left, its mark), along a lane of the gap **40 px clear of the blocks at least**, across the columns between on a track clear of the blocks, into the mark of the other row; the arranger `blocks` routes them and widens each gap to its lanes.
- **What is drawn is searched** with the framework's search (`@react-doc/.../card-diagram-impl.md#search`): the magnifier, or Ctrl/⌘+F while no dialog is open (the app has no find of a page for the framework to register with, so the page answers the key itself). The bar stands under the buttons of the top right; an icon node is found by its name, the line under it and its badge, never by its icon or tones.
- **A line meets a resource at its words** ([a principle of the app](dmt_core_principle.md#the-app): a line meets an item at its words): leaving at its right, just after the end of its words, the anchor `text` (in the second view too, for a row of a block however short its name: *aa webapi —*); arriving at its left, at its mark. At the height of the title (`titleOffsetOf`, `titleRiseOf` in `graph/graph-diagram.js`; routes with corners take the same height); a row of a list (a compact node) has its words on one line, its title the middle. The anchor stands 12 px after the words, past the node when they fill it: the router counts it (`TEXT_ANCHOR_GAP`), so no line turns behind where it starts.
- The same graph gives the same scenes (the `signature` of the provider), so the camera a reader left stays while nothing changed. **Every name a scene draws is in the signature** (of the thing, its parts, what it is of): a provider of the same signature is taken without its scenes being read again, so a name left out stays as it was after a rename.

## Example resources

**Example data is managed by the app, an instance at a time** ([dmt_impl_example.md](dmt_impl_example.md)): an instance of a type (*Small*, *Medium*) is added as many times as wanted, each a data folder of its own, reset and removed on its own in *Settings › Example data* (also *Example data…* in the menu of the header line); the examples are shown or hidden together, there and by the button *Example data* of a landing page. Their state is known from the graph (`store.isExamplePresent`: a resource of one is there; `store.isExampleHidden`), so the button is there exactly while an example is.

**An example relates only to its own instance** ([dmt_core.md](dmt_core.md#example-data-is-isolated)), and the app offers nothing else: wherever a person chooses what a resource names, the choice lists the resources of its data folder (`store.folderOf(resource)`, `store.listOfFolder(list, folder)`): the target database of a new migration plan follows the source (a target of another folder is chosen again), the parameters of a migration check plan the plan, the connections of a database or a pool it, a diagram and what it is attached to each other, the sources a new diagram is imported from what it will explain. The texts saying where a new resource lies say *your data* or *the example Small 1*, never a partition.

**What the example made is marked one way everywhere**: the word EXAMPLE in small capitals in a dashed outline after the name (`ExampleMark` of `@wwf971/react-comp-misc/mui/index.jsx`; in a diagram, the `badge` of an icon node, which looks the same): on the page of the resource, wherever it is named as a link, in the lists, in the side panel and on the overview. Never the word *example* put into the name or into the line under it: **the name starts with the short label of its instance** (`S1 Legacy`, `M2 plan`), so two instances are told apart where a name stands alone (a choice, a message), and a person reads the instance as its type and number (*Small 1*: `store.exampleLabel`). A canvas of an example database is an example too. The names the example gives say nothing of a real system ([dmt_impl_example.md](dmt_impl_example.md)). **The config `example.isHidden` hides them**: the side panel and the overview are drawn from `store.graphToolShown` (the graph of the tool shown without its examples, a collection counting what it shows), the lists from `store.listShown(list)`; the path of an example still opens it.

## Resource files

**A resource is a file a person drops on the window, or writes out** ([dmt_impl_file.md](dmt_impl_file.md#in-the-app)): dropped, it is opened as External in the app (its path from the preload's `pathOfFile`), shown under its kind in the side panel with the mark *External* (`ExternalMark`: solid, the file and whether it has changes not saved under the pointer), and every page of it stands under **the bar of its file** (`file/ExternalBar.jsx`, over `main`, the page scrolling under it): the file, its folder, whether what is shown is saved in it, and *Discard…*, *Save*, *Save as…*, *Close…* (or *Read it again…* and *Save over it* for a file changed on the disk). A browser has no path of a file: a drop or *Import a file…* shows what it holds and imports a copy (`file-import`). *Export {name}…* of the menu of the header asks for the container as two cards, then where. A kind the tool does not show is refused, saying which tool takes it.

## The page of a database

**Opening it reads nothing from the database**: it shows what was read, with when, and offers the actions that read ([The object of a database](dmt_impl_schema.md#the-object-of-a-database)). **It is shown in one of two modes**, switched at its top right beside *Remove* and remembered for every database (uiState `database.mode`): its **overview**, a canvas of everything read from it and done to it ([The overview of a database](#the-overview-of-a-database)), the first, and its **details**, its sections. The head is the same in both (`Page`, the overview `isFill`: what it holds fills the page under the head), so switching moves nothing above what changes.

```text
◉ name ✎   [API system]                                  [ Overview | Details ] [Remove]
lead
── Details ────────────────────────────────────────────────────────────────────────────────
[ Connections: the default one marked, pools ]  [ In the migration: the plans it is a side of; API system, read last; check ]
Tables        [ search ]  count                                  [Read the names again]
              (tag)(tag)(tag) …   display name and logical name; a dot: its columns were read
Option sets ⤓ [ search ]  count                                  [Read them again]
              (tag)(tag) …        the global ones, and the local ones of the tables read (a dot)
Scans and canvases ⤓                                             [New canvas]
              a table: every scan with what it made last (run, run again), the canvases made by hand;
              its kind (a scan into a list, a scan into a canvas, a canvas made by hand), how many it
              holds, when it was read, its versions; remove it
Scopes        [Import a scope…] [New option set scope] [New table scope]
              a table: its scopes (sets of tables, of option sets), their items, groups, what each finds
Migration order                                                   [Plan the order…]
              a table: the orders computed for its tables, from what, their levels and cycles
Activity      the scans run and the orders planned, as messages
```

- **Names as tags under a search** (`NameTagSearch`, `components/NameTag.jsx`): the tags wrap into a fixed number of rows and what does not fit is not shown, so many names take little room; typing narrows them and marks the words typed, and the rows follow how many names there are in all, never what is typed, so the page keeps its height. A tag opens the table (its columns, its option sets as cards with their values, when it was read, *Read it again now*, and putting it on a canvas of a person, new or existing) or the option set (its values and labels, the columns using it), each in a dialog. A table never read is read from the database when its tag is opened, and kept nowhere until it is put on a canvas.
- **The table of scans and canvases does not move while a scan runs** ([Columns that keep their width](#columns-that-keep-their-width)): *Read* is as wide as a time whether a row was never read, was read, or is being read (its progress fills the cell: the count padded to the digits of the total, the table read ending in an ellipsis), *Count* as wide as four digits, and the kind of a scan is what it makes, said before it runs (the option-set scan makes a list and a canvas: `productAlso` of its declaration in `SCAN_ACTION_LIST`). Its buttons each stand in a place of their own (`RowActions`): remove, its versions, then the run of the scan, last, so every run button stands in one line down the table; a scan with other parameters has a narrow caret after its run button (`ActionMenu` `isNarrow`), and the other rows keep that place empty. A row opens its canvas.
- **A scan is a request sent to the database** (`database.scan`, `view/database-act.js`, the same from either mode): only the requested action runs. Its busy key includes both database and action (`scan:{database}:{action}`), so a table-name scan never gives the option-set button a spinner, or vice versa. Other scan controls remain disabled until it finishes, matching the backend's one-scan-per-database rule. Only the matching scan row shows available progress, and its reply stays under *Activity*. Custom-canvas rows keep their saved read time, including while progress has been cleared and the resource refresh is still finishing.
- **The API system is said, not chosen here**: it was chosen when the database was made.
- **Its scopes** are the general section of the scopes of a holder (`ScopeSection`, [dmt_core_scope.md](dmt_core_scope.md#in-the-app)): made at once and opened, a row opening its page.

### The overview of a database

**Everything read from a database and done to it, on one canvas of scenes, as the landing page of a tool stands its resources** ([The overview](#the-overview)), and a result opened where it stands, as the scenes of a migration check plan are ([chk_impl_ui.md](chk_impl_ui.md#the-scenes-of-a-plan)): a viewport of scenes filling the page (`view/DatabaseOverview.jsx`; its scenes `graph/database-scenes.js`, `databaseProviderBuild`). Every segment of a path is a scene:

| path | the scene | a click |
| --- | --- | --- |
| `/database` | **a [block board](#the-block-board)**: *Connections* (and pools), *Actions* (every scan with when it last ran, *never run*, *running…*), *Table scans* and *Option set scans* (each result with how many it holds, and the version and the scope it is shown with when they are not its head and every one), *Canvases made by hand*, *Scopes* (each group one step in under its scope), *Migration orders*, *In use* (what names the database: a migration plan, a migration check plan). Two views: **what is made from what** (a line from a scan result and from a scope to each order computed from them) and **the blocks** alone | a scan result, an order: its scene; **an action: its row of the table of scans of the details, marked** (the page switches to *Details*, the row scrolled to and shown chosen; `store.rowShow`: a mark only the app sets, never a click in the table, cleared when the page is left), not run: it runs from its right-click; a canvas made by hand, a scope, a connection, what uses it: its page; a dashed row: what it makes (a form, or made at once); the head of a block of lists, and *N more*: the details |
| `/database/scans`, `/database/orders` | the scan results; the orders | one: its scene |
| `/database/scans/{canvas}` | **one scan result**: the scenes of its canvas (`canvasProviderBuild` of `Canvas.jsx`, what the page of the canvas draws: the ER diagram or its index, the matrix, the relationships, a table, a lookup, an option set) | as on the canvas |
| `/database/orders/{order}` | one migration order: its scenes (`tableOrderProviderBuild`, [The migration order](#the-migration-order)) | a table: what was read of it |

- **A result is mounted, and read when it is gone to** (`switchProviderCompose` of cloud-dev-vis: `@react-doc/package/cloud-dev-vis/doc/card-diagram-flexible-switch.md#sources-of-scenes`): until it is there its scene says it is being read; then the scenes of the result stand under its path, the path bar naming them (*S1 Legacy › Scan results › Scan: every table › account*). What was read of a result stays drawn while another reading of it is read, so choosing something moves nothing until it is there; a result whose new reading has other views (a scope keeps it under the size of an index) stays shown at its default view.
- **The version and the scope a scan result is shown with are chosen in the bar of the viewport, while it is shown** (two chips after the path: `ReadingChips`): *Head* (it follows every new scan) or one of its versions, listed with when each was read and its note; *No scope* or a scope of the database of the type of the scan (of tables for a scan of tables, of option sets for the scan of option sets), or one group of it, with what it keeps beside its name (*Members:Core · 2/7*). Both are remembered per database and result (uiState `database.readingChosen`), and the result is read so (`canvas/get { version, tableScope | choiceScope }`, [Canvases](dmt_core_database.md#canvases)): a table scope keeps its tables and the option sets they use. A version gone since is forgotten and the head shown; a scope that keeps nothing draws a note saying why. The bar is the viewport's own (`DiagramScenes` takes `barTrailing` as a function of the store of each viewport), so the viewport as large as the window has the chips too and follows its own scene.
- **What can be done** is a right-click (the commands of the scene, as in a migration check plan): on the board, every action, planning an order, a new canvas or scope, the connections; on an action, running it (greyed out with why while a scan runs or nothing reaches the database) and showing it in the details; on a scan result (its row, or in its scenes) running it again, **planning the migration order of it as it is shown** (its version and scope: the order opens in its scene once made), its versions, opening its canvas as a page.
- **Nothing of a scan is drawn twice**: the details keep the lists (names as tags, the table of scans with its progress, the activity); the overview the structure. A canvas made by hand is edited on its page, so its row opens it.
### The migration order

**The order the tables of a database can be migrated in** ([dmt_core_database.md](dmt_core_database.md#the-migration-order-of-tables)) **is the plugin *Migration order planning*** (`src/plugins/mig-order-planning/`; [In the app](dmt_core_resource.md#in-the-app)). It is planned from the section *Migration order* of the page of a database (a section the plugin adds: `OrderSection.jsx`), from the overview of the database, or from the page of the plugin: *Plan the order…* asks what it is planned from (the table scan results found in the workspace, those of this database ticked at first, or one loaded from a file: `kind/ItemPickField.jsx`) and for which tables (every table read, or a table scope with its groups: `ScopeRefField`), runs the action `plan`, and opens the order. Each order is a row of the section (those planned from what the database holds), of the page of the plugin (`OrderHome.jsx`: every order, the scan results loaded, what was done, the exports written) and a page of its own (`OrderPage.jsx`, `{root of the tool}/plugin/mig-order-planning/order/{id}`):

| part | what it shows |
| --- | --- |
| the head | how many tables, levels and cycles; whether the tables go in a plain order |
| the cards | what it was planned from (the scan results and the scope its execution took, each held against what is there: a link, or said gone; when the execution is gone, as the order itself says them), and what it found, in figures |
| **The order in scenes** | a viewport of scenes (`graph/mig-table-order-scenes.js`, `tableOrderProviderBuild`): **a block per level** ([The block board](#the-block-board)), its rows the tables of the level, **a cycle a row of its own with its tables one step in**. Four views: *Levels*, the blocks row after row in the order they are migrated in; *With lookups*, the levels left to right, a line from each table looked up to the table looking it up (offered while the lookups are few enough to be read); **Swimlanes** (`tableOrderLaneBuild`), a lane per level top to bottom, its label at its left, the tables of the level small labels with both names in it, **a cycle a group of its own in its lane** headed by what it is (its head takes the first slot, its tables four a row after it): a line from each table, out of its top, to each table it looks up in an earlier level, into its bottom, **between the labels, never through one, in the look of *With lookups***; the lookups between the tables of a cycle under its rows, in its amber, the deferred ones dashed; **a table looking itself up is a cycle of one table in every view**: the mark of a cycle on its row or label (Levels, With lookups, Swimlanes), a dashed amber loop out of it and back into it (under its label in Swimlanes, at its right on the page of a cycle), amber with ↻ on the diagonal of the Matrix and of the matrix of the Excel (the lines between levels are left out when they are too many to be read, the lanes still drawn; made when first shown). Every label stands in a slot of one width at the same places in every lane, so the gaps between labels line up into channels; **the swimlane arranger** (`graph/swimlane-arrange.js`, the app's own) moves the rows apart until each gap between two rows holds the lanes of the lines turning in it (half under the row above, half over the row under, a lane or a group growing with it), then routes every line with the framework's `lanes-down` (the lane router of the block board turned a quarter: a lane of its own in a gap, down a channel past the rows between), **never left of the labels of the lanes** (a fence in every row up to their right edge, the router's to keep off while it routes, gone after); **Matrix** (`tableOrderMatrixBuild`, the framework's `card-matrix`, offered up to `MATRIX_TABLE_MAX` tables, made when first shown): a row and a column per table in the order they are migrated in, a dot where the table of the row looks up the table of the column (red: deferred; the count of its columns beside it when more than one; the columns in its title), so every lookup but those of a cycle stands under the diagonal; a thick line before the first table of a level (`isGroupStart`), a cycle a cross (`band`: its rows and columns amber, lighter where they cross); a header opens its table. The Excel export draws the first three as shapes and the matrix as cells ([dmt_impl_plugin_mig_table_order_excel.md](dmt_impl_plugin_mig_table_order_excel.md)). A level past the rows a block shows opens whole; **a cycle opens its tables as cards one under another in the order they are written: at their left a line per lookup written with its row (down, from the table looked up to the table looking it up), at their right, dashed and said so, a line per lookup deferred (up: it waits for a table written later)**; a table opens what was read of it. Every segment of a path is a scene (`/order/level-3`, `/order/cycle-g4`) |
| **Download** (the menu beside *Remove*) | *Save as a file, to load again…* (the order as a file of an item), and *Export as Excel…*: the order written as an Excel workbook, a special export: a summary, the tables in order with a row per lookup, the cycles with their lookups deferred, the tables looked up from outside, every table and column by both its names ([dmt_impl_plugin_mig_table_order_excel.md](dmt_impl_plugin_mig_table_order_excel.md)); also a command of an order in the overview of its database |
| **Cycles**, **Tables in order**, **Tables looking themselves up**, **Looked up from outside** | tight tables: each cycle with the order of its tables and the lookups deferred; every table with its place, its level, how many tables it looks up and is looked up by; the tables taken to be there already |

## Canvases

A **canvas** ([Canvases](dmt_impl_schema.md#canvases)) is tables of a database as they were read, looked at together. Its page says how it was made and when it was read, its database, its tables (a list opening one), and offers to read it again (a new version; a dot on the history button when the last reading found changes, and a dialog listing what changed in each reading), to duplicate it as a canvas of one's own, to draw the system columns too, to remove it. A canvas made by a scan is also seen in [the overview of its database](#the-overview-of-a-database), at a version and narrowed to a scope.

| | a canvas made by a scan | a canvas made by a person |
| --- | --- | --- |
| drawn as | a viewport of scenes with a path system of its own (`CanvasLook`, `migrationDbProviderBuild`): the canvas, a table with what refers to it and what it refers to, a lookup, an option set, a table from outside. A canvas of more than 40 cards opens on an index of them (one card, grouped by kind) instead of a diagram. The first scene also has the views of **relationships**, however many tables there are: every table a card, a label or a small square, by how many there are (150, 10,000) or as the reader chose ([The relationships of a canvas](#the-relationships-of-a-canvas)), scattered so that what a line joins stands near, a line to each table it looks up, an N:N relationship in a look of its own, with the global option sets or every option set its columns use; a search finds a table by either name even as a square. Each kind of table, of option set and of line has a look of its own, which a legend pinned to the top right of the viewport says (`@react-doc/package/cloud-dev-vis/doc/power-platform-migration.md#one-database-alone`). The words of the scenes are the app's (`sceneLabels`) | one diagram: **looked at** (panned and zoomed, nothing moves) until **Edit** (or a double click on it) opens it in the visual editor of the framework (`DiagramEdit`); **Save** and **Cancel** end the editing |
| changed by | running its scan again | a double click on empty canvas, while it is edited, opens **the create panel of the editor**, which the app fills (`@react-doc/.../card-diagram-impl.md#sources-of-the-create-panel`). Its first entry is the action **Add tables**: the panel goes into a state, said in a line over its field and left by Escape or its button, where tables are found by words and ticked, then read from the database and placed together (**Add tables…** of the header opens the editor with the panel in that state). Under it stand **the tables of the database found by the words typed** (the names listed last; none listed yet, they are read then; no table by these words, the panel offers to read the names again); the table chosen is read then and placed where the click was, with the option sets its columns use and the lookups to and from what the canvas holds. Cards are dragged; notes, color blocks and lines are added by hand; a card removed takes its table off the canvas when the drawing is saved |
| saved | by the backend, when the scan ends | **Save** of the editor's bar (in the header of the page): a new version, and the canvas is looked at again; **Cancel** leaves the editing with the drawing as it was saved |

Adding one or several tables to a user's canvas first synchronizes its database cards, then applies the existing **er-lanes** arranger to its lookup and choice lines (`src/graph/canvas-diagram.js`). Both nodes and routes enter the draft in one `graphSet` history step: undo/redo includes the routing, and Save keeps it. Cards stay where they were placed, hand-drawn routes remain untouched, and any arranger reports appear in the editor. Opening or refreshing a saved canvas does not automatically rearrange it; existing drawings can be routed explicitly through Arrange.

**A canvas is read and drawn without holding the page.** Reading it is a request: the page goes on meanwhile. Drawing a large one takes the page a moment, so a canvas given to `CanvasLook` is drawn only once a cover over the place of the canvas is on the screen (two frames later, in a transition), and the cover goes when it is drawn; while it stands the canvas under it takes no click, wheel or drag, and says what is happening (*Loading the canvas…*, *Drawing the canvas…*).

### The relationships of a canvas

**How the views Relationships draw the tables is the reader's choice**, made with the chip in the bar of the viewport while such a view is shown (`RelationShapeChip` of `view/Canvas.jsx`): *Automatic* (the default: cards up to 150 things, labels up to 10,000, then squares), *Cards*, *Labels*, *Squares*, each saying under it what it draws. It is remembered per canvas (`uiState` `canvas.relationShape`, by canvas id; *Automatic* forgets it), since one canvas may hold a few tables and another thousands, and it goes into the provider of the scenes (`relationShape` of `migrationDbProviderBuild`, in its signature, so the scenes are drawn anew). **A shape past what it draws well is warned of**: its line in the menu says it is slow, in the color of a warning, with the count and the limit, and choosing it asks once more in a dialog (*Draw 300 tables as cards?*: what it costs, that the choice is kept for the canvas and *Automatic* gives it back) before it is drawn; the limits and the count are the framework's (`MIGRATION_RELATION_SHAPE_MAX`, `migrationRelationIsHeavy`, `migrationRelationCountOf`).

Every option set is a card of its own in both, local ones too. A table of a canvas says whether a migration plan of the workspace holds it (`isInPlan`). The table maps of a migration plan are drawn with the same views: the tables of both its sides and its maps made into the items those views draw (`migPlanMapView`, `migMapProviderBuild` of `graph/mig-map-scenes.js`), so its scenes are seen in the app with no react-doc running.

## Block maps

**Many small things of one kind are drawn as a map of blocks, each block's look saying its state**, read at a glance as a disk scan is: where the work is, what is done, what failed.

```text
@wwf971/react-comp-misc/mui/BlockMap.jsx the drawing, knowing nothing of what a block stands for
  <BlockMap stateList sectionList onBlockClick? />
    stateList     [{ id, label, tone, look }]   look: outline (not there yet) | soft | fill | stripe (partly)
                                                | pulse (at work now: filled, sending out a ring)
    sectionList   [{ id, label?, groupList: [{ id, label, note?, blockList: [{ id, state, title?, fieldList?, mark? }] }] }]
                  mark: a short text drawn in a block (one or two characters), where blocks are 14 px: the
                  number of the worker on a task going, in every map of tasks (a batch of the Migration check,
                  of the Migration check execution tool)
  <BlockMapGroup sectionListList> … the maps shown together … </BlockMapGroup>
  columnTitle?  { name, status, block }: **the map as a table**, a row a group under a heading row, a line
                between the rows: the name of the group at the left, its blocks at the right, and between
                them its status in two lines, as wide whatever it says (a run updates it; nothing moves):
                  group.status           { label, tone }   a word in the tone of its state
                  group.statusPartList   [{ text, tone?, title? }]   its numbers, a part in a tone where
                                         the colour says something (passed in green, not passed in red)
                  group.blockText        said in place of blocks, of a group that has none by nature
  a legend of the states in use with their counts; the groups, each a label and its blocks; what is
  said of a block when the pointer is on it. One listener and one tooltip serve every block; the
  blocks shrink as they become many (blockSideOf of @wwf971/react-comp-misc/mui/block-map-data.js: 14, 11, 8 px)
src/blockmap/block-data.js   what the maps of the app show: the layer reading the answers of the backend
  poolBlockMap            the connections of a pool, as its last test found them: not tested, answers,
                          answers as a user another also is, does not answer
```

A new map is a list of states and a function making sections of blocks; nothing of `BlockMap` changes.

**The actions of an execution are a table of this kind** (`columnTitle`): what runs at the left, its blocks at the right, its status between them, the first line where it is and the second what it did so far, the numbers that passed in green and those that did not in red.

| execution | a row | status, first line | status, second line | blocks |
| --- | --- | --- | --- | --- |
| migration (`actionBlockMap` of `view/MigExec.jsx`, `groupStatusPartList` of `graph/mig-plan-scenes.js`) | a group of actions of the plan | the most telling state of its actions (`groupStateOf`) | a group migrating records: `{records} ({created or the same} / {in conflict or failed}) · {done} / {count} actions`; any other: `{done} / {count} actions`, then how many failed | an action each |
| migration check (`checkBlockMap`, `actionStatusOf`, `actionStatusPartList` of `view/check-data.js`) | a check action, its two tables under its name | where it is; done: *clean* or *not clean* | a row comparison: `{rows read} ({the same} / {not the same}) / {rows of the source table}`; a row count: `source {count} · target {count}`, the target green when the two are equal | a batch each; a row count has none by nature: *counted in one pass: no batches* |

What a part counts is said when the pointer rests on it (`title`). A new kind of action gets its line in the function of its execution, never a column of its own.

**A block has one size wherever it is drawn, and no page chooses it.** `BlockMap` takes no size: the side of its blocks follows how many there are (`blockSideOf`), so the accounts of a pool, the workers of a run, the batches of a check and the actions of a migration all look alike. **Maps shown together stand in one `BlockMapGroup`**, given the sections of each (the workers and the batches of a migration check execution: `ExecBody` of `view/CheckExec.jsx`): they take one side, that of the largest, so a block of one is never larger than a block of the other however many each holds. A new page drawing several maps puts them in a group; a block of another size is a defect.

## The messages

**What is done on a resource is shown as a message, not as a box that comes and goes** ([dmt_impl_message.md](dmt_impl_message.md)). A button that does something (Test, on a connection) sends a request (`store.messageSend(kind, target)`); the thread appears at once on the page of the resource under *Activity*, running, and the reply fills it in. `view/Message.jsx`:

| | |
| --- | --- |
| `MessageThread` | a thread as a card: one standard line (state, title of the request, title of the reply, how long it took, when; in the panel also the resource it was sent to, which opens it), and under it the content of the reply, open or folded |
| `MessageContent` | the blocks of a content: text, fields, table, code, and a component by its name (`MESSAGE_COMPONENT`: `connection-identity`); a name not known is drawn as the fields of its data |
| `MessageSection` | the latest threads of a resource and of what it holds, on its page, the newest open |
| `MessagePanel` | every thread, in a panel at the right of the window, opened from the header line **of either tool**: of the resource shown, or of everything. It is the history of the tool. Under its head, the log itself: how many messages are kept on disk and how much room they take, and the button that empties it (a form says what goes; `store.messageClear`) |

A thread is copied whole by the button on its line (`messageThreadText`: its standard line, then every block as text), which is how what a failed conversion left is sent on ([s2f_impl_ui.md](s2f_impl_ui.md#the-context-of-a-conversion)). A note (something kept that nobody asked for) shows what it holds itself under its line, as a request shows its reply.

The store holds the messages as the backend keeps them (read with everything else, in either tool), with the requests still running here; `store.messageNote` keeps a note.

## Errors

**An error says where it came from.** A notice at the bottom right says what went wrong in one line; an error there has **Details**, a dialog of its own (`view/ErrorDetail.jsx`) that opens over whatever dialog is open (the settings an error came from stay under it):

| | |
| --- | --- |
| what went wrong | the message |
| when, page | the time with its zone, the tool and the path shown |
| doing | the action of the app (the busy key of `store.run`: `example-add:small`, `mig-plan-map-set`) and its phase: *saying what it did, after it was done* when the action succeeded and saying so failed (an error of the app, not of the action), *not caught*, *a promise no action waited for* |
| came from | the backend refused what was asked, or the app itself |
| request, answer code, asked with, what the backend sent with it | the api, its code, the parameters it was asked with (every value of a key naming a secret masked: `paramMasked` of `api.js`), the data of the answer |
| where in the app | the stack of an error of the app |
| earlier errors | the last 30 errors, each opened in its place |

*Copy* puts all of it on the clipboard as text, to send on as it is. The store keeps them (`store.errorList`, `errorNote`, `errorKeep`; an `ApiError` carries `api` and `param`): `store.run` notes what its action threw with the action's key, `messageSend` with the kind of the message, and an error said in words (`noticeSet('error', text)`) is kept with the place it was said at. An error nothing caught (a render failing, an unhandled rejection) is noted too (`useUncaughtNoted` of `App.jsx`), the loop warnings of ResizeObserver left out; the same error again within 1.5 s is one.

## Languages

English, which the code is written in, and Japanese (`i18n.js`, `i18n-ja.js`; a part of the app may keep its Japanese in a file of its own merged there, `i18n-ja-{part}.js`: `core`, `mig-plan` (the migration plan, `JA_MIG_PLAN`), `mig-run` (its executions and reports), `check`, `scope`, `data`, `file`, `worker`, `logic`, `components` (the shared components: the other apps read it as it is), `s2f-tsql`; a key is in one file only, and a word that means something else in another part is another English text there). **A text is translated where it is drawn, by its English wording**: `t('Read the schema')`, and with what it names `t('{count} tables of {name}', { count, name })`, the places keeping their braces in every language, in any order. A language is a dictionary from the English wording; a text it does not hold is drawn in English, so a new text never breaks a language (`window.dmtTextMissing()` lists the texts drawn so far that the language shown lacks).

- The shared pieces translate the texts they are handed (`@wwf971/react-comp-misc/mui/index.jsx`: the title of a column, the label of a pair, the word of a state, what a button says, a notice), so most of a view needs no call of its own.
- What the backend words (the labels and texts of the resource graph, what a form asks, the titles of messages) goes through the same dictionary, with patterns for the texts carrying a number (`4 connections`, `18 of 18 steps`). The reasons of errors stay as the backend says them.
- A word that means two things in English is told apart by a context: `tc('source', 'text')` is looked up as `text::source` (the text a translation is made from), while `t('source')` is the source of a migration.
- <a id="a-word-shown-otherwise"></a>**A word a person reads otherwise than the code says it**: the model, the code and the documents say *check action*; a person reads **check item** (検証項目). In Japanese that is only what the dictionary says. **English has a small dictionary of its own for it** (`i18n-en-check.js`, `EN_CHECK` and its patterns, read by `t` like any language: *Check actions* is drawn *Check items*); a text it does not hold is drawn as written, and is not counted missing. A text of the Migration check naming an action gets its line there with its Japanese; **where the check drew a word the Migration tool draws too** (*Actions*, *{count} actions*, *No action.*), it draws words of its own instead (*Check actions*, *{count} check actions*, *No check action.*), so the Migration tool's *アクション* stays. Not every sentence of the check has its line yet: those say *action* in English until they do.
- **One English word has one Japanese**, wherever it is used: the parts are merged into one dictionary, so a word written twice with two Japanese is decided by which part comes last, whatever place draws it (a column *Read*, the time something was read, once showed 読む, the verb, from another part). Where the places of a word mean two things, the English is told apart (*Written*, the time, and *Rows written*, a count; *When*, a time, and *When it is done*, before or after the migration). A test keeps it (`principle.test.mjs`).
- **A heading says what is there, never a verb**: the title of a column, the label of a field or of a key/value row is a noun in Japanese (*Read* 読み取り日時, *When* 日時, *Include* 対象, *Try a value* 試す値); a verb is for what a button or a menu item does (開く, 閉じる).
- The name a resource gets when none is typed is in the language shown (`接続 5`).
- The language is chosen in the header line and remembered (`localStorage`); until a person chooses one, the app is shown in the language of the config key `language.default` ([dmt_core_config.md](dmt_core_config.md#the-keys)), kept from the last time it was read so the next start draws in it before the backend answers. Its default is `system`: **the language of the system** (`navigator.language` of the window, `systemLanguageOf` of `i18n.js`), and **Japanese, never English, when the system's is not a language the app has or cannot be told**; the same holds before any config has been read. The Migration check execution tool follows the same rule (it has no config key for it). The app is drawn anew when it changes. The small window of the start reads the same choice.

A new language: a dictionary like `i18n-ja.js`, named in `LANGUAGE_LIST`, `DICTIONARY` and `PATTERN_LIST` of `i18n.js`.

## The forms

**A plugin of the mechanism has a panel of its own** under `{root of the tool}/plugin/{instance}` (`src/plugins/plugin-host.jsx`: the route, the panels by plugin, the page listing the plugins; [dmt_core_plugin.md](dmt_core_plugin.md#in-the-app)); the side panel lists the plugins of a tool under *Plugins*. **A plugin of the framework has its panel the same way** (the plugins of the workspace, shown by every tool working on databases: Migration order planning, ER diagram visualization, Option set listing), and what every one shows the same way is built once (`src/kind/`: an input chosen among what is found by type or loaded from a file, `ItemPickField` and `ItemSelectField`; what it holds, what was done, what it wrote for people, `KindParts.jsx`; the acts over the one api, `kind-act.js`). **What a plugin adds to the page of another resource it says itself** (`actions`, `sectionList` of its panel; `src/plugins/index.jsx`): an entry of a menu place of a page (`PluginActionMenu`: the menu beside the option sets of a database, beside its scans), a section among a page's own (`PluginSectionList`: the migration orders of a database); a page names the place, never a plugin. Shared `ActionMenu` renders the actions of a slot in a dropdown from an icon-only button, placed beside a heading by `Section.titleAction` without changing existing right-aligned actions; the page of a database has a download button beside *Option sets*. Its sole item now, Export as Excel, and its panel are described in [dmt_impl_plugin_option_set_export_excel.md](dmt_impl_plugin_option_set_export_excel.md). Beside *Scans and canvases* is the download menu of the slot `database` / `canvas`: Export the ER diagram as HTML ([dmt_impl_plugin_er_diagram_html.md](dmt_impl_plugin_er_diagram_html.md)), whose file is drawn by the viewer bundle, a second entry of the renderer (`frontend/viewer/`). The page of a migration order has the menu of the slot `table-order` / `order`: Download the migration order as Excel ([dmt_impl_plugin_mig_table_order_excel.md](dmt_impl_plugin_mig_table_order_excel.md)).

**A dialog keeps its size while it is open**: what is done inside it (a row chosen, a field shown or hidden, a text loaded) never makes it jump (`FormDialog` of `@wwf971/react-comp-misc/mui/index.jsx`).

- It stands at a fixed distance from the top of the window, not in its middle: when it grows, it grows downward, and what the reader looks at stays where it is.
- A detail dialog (`DetailDialog`: tables, option sets, versions, changes, the remembered layout) has one height whatever it shows: its content scrolls inside, and a part with `flex: 1` takes the room left (the text of a version).
- A form grows when something is added to it and never shrinks while it is open: a field that goes, or a line that empties, leaves its room.
- Its width is that of its size (`width`), whatever it holds.
- Inside, a line whose words depend on what is chosen keeps one height in every state, and is never left empty (*Choose a version…*, *This version can be made…*); a field that comes with a choice stands beside it in the same row rather than under it (the name of a new group beside the choice of the group).

Every form is a dialog over the page (`view/Dialog.jsx`, `FormDialog`), opened with `store.dialogOpen(name, param)` from a button of a page, the **+** of the header or a dashed node of the overview: another folder worked in, the example; a connection made, signed in, its place, its secrets, its options; a database made (with its API system, chosen once), bound, removed; a canvas made, removed; a resource renamed (one form for every kind, opened by the pencil beside its name: `Rename`, [Renaming](dmt_impl_project.md#renaming)); a table or an option set of a database looked at; several tables added to a canvas; the changes of a canvas; a data item of a database with its versions; a migration plan made (a questionnaire), its table maps added, a map with its columns, an option set mapping, its options and steps by hand; an execution made. A form does its action, reads everything again, closes, and goes to what it made. **No form asks for an id** (the tool gives it), and a name is never mandatory: the field shows in grey the name the resource gets when it is left empty. A form shows only what means something for what is being made: a connection's fields follow its authentication (`connection/method/list`), with what is seldom needed behind *More options*. A new connection of a Microsoft account takes user and password at once and connects with them; with no password it goes on to the sign-in; and where the account sees several environments and none was named, to a list of them to choose from. The environment is typed in whatever form a person has it, and the form says back what it took it for (`environment.js`): an environment id, the address of a portal page holding one (the id alone is kept, and shown set apart), the url of a database (kept as `https://{host}`), nothing; a text that is none of these is said not to be recognised, and the form does not go on. A page holding more of a resource than the lists reads it again when everything is read again (`store.refreshCount`).

## Numbers

<a id="numbers"></a>**A number of the app is typed, stepped or dragged sideways, the same in every form: `NumberField`** (`components/NumberField.jsx`, its pure part `number-value.js`, tested in `frontend/tests/number.test.mjs`), never a `TextField` of type number with its two chevrons. Its behaviour is the number value of react-comp-misc (`NumValue`, the numbers of its `PropEditor`, as in Blender), the one the edit card of a diagram has; its look is Material UI's:

- **a drag sideways** moves the value a step every 8 pixels, shown as it goes; let go, it is kept. While it is dragged a *Cancel* stands under the field: let go there, nothing changes.
- **a click** (no drag) types it, all of it chosen: Enter or leaving keeps it, Escape puts it back and leaves the dialog open. Tab into it types it too. The click that ends a drag types nothing.
- **− and +** a step down or up; ArrowDown / ArrowUp while typing (Shift: ten steps).
- It keeps its step (its decimals) and its bounds (`min`, `max`) whatever is typed or dragged; a text that is no number puts the value back.
- **A field that may be left empty** (`isEmptyAllowed`: it then takes a default, shown in grey as its `placeholder`: a setting of the workspace, what the plan says) is emptied by typing nothing; a step or a drag from empty starts at that default.
- Disabled, it says why (`disabledWhy`, through `WhyDisabled`).

`onChange` gets a number, or `''` when emptied, only when the value changes.

## The settings

**The settings of the app are one dialog of sections** (`view/AppConfigDialog.jsx`, *Settings…* in the menu of the header line; *Data folders…* and *Example data…* of the menu open it at their section), listed at its left:

| section | what it holds |
| --- | --- |
| General | the keys every tool shares (the language at the start) |
| Example data | the examples shown or hidden (one switch for all), and that an example relates only to itself; **the types** (*Small*, *Medium*), each with what it holds and *Add* (a new instance every time); **the instances** the workspace holds, each with its name (*Small 1*), its id, how much of it there is (by kind), when it was made, whether it was finished, *Reset…* and *Remove…* asking once more in its row what they take away, and where its items and its files lie. **While an example is being made, made again or removed, the *Reset…* and *Remove…* of every instance are greyed out, saying why** (the one being made: *It is being made*, its card there before it is finished); one left unfinished by an add that failed keeps them, to be removed |
| Data folders | the workspace worked in (its folder, shown in the file browser by the app), *Use another workspace…* (the workspaces the app knows, or any folder), and where the resources are kept: your data (new resources go there), then each example instance (managed by the app: its actions are in Example data), then each file opened as External (its items while it is open), each with how many resources and its folder |
| {a tool} | the keys of one tool, for each tool the executable holds that has some (Migration, Migration check) |
| Layers | where the values come from: the layer a change goes into, the layers in the order of the stack, made, put out of use; what a layer holds that no key takes |

**The section of a key is its group** (`group` of `backend/dmt/core/app_config_declare.yaml`: `general`, `example`, or a tool), so a key of one tool is listed apart, and an executable without that tool does not list it. A key is changed where it stands (a switch, a number, a choice); the layer it came from stands beside it. Paths are words of the app (never monospace), with a button showing their folder.

## The store

The shape the app was left in (pane sizes, what is folded, column widths, modes) is a store of its own, `uiState` (`src/ui-state.js`), read before the first page is shown and written as it changes ([Remembered state](dmt_impl_config.md#remembered-state)); a view reads `uiState.get(key)` and writes `uiState.set(key, value)` instead of the storage of the browser.

`AppStore` (mobx): `workspace` (the folder the resources lie in), `isSideShown`, `graphByTool` (the graph of each tool the executable holds, replaced whole on every read; `graph` is their union, `graphTool` the one of the tool shown), the lists (`apiList`, `databaseList` each with its canvases, `connectionList`, `poolList`, `planList` (the migration plans), `execList`, `migReportList`, `diagramList`, `checkPlanList`, `checkExecList`, `fileList`, `sqlQueryList`, `sqlGroupList`, `sqlTsqlList`), `path` with `historyList` and `forwardList`, the tool shown and its landing page (`tool`, `root`, derived from the path; `toolBase`: the tool a base resource is shown in; `toolPathLast`: where each tool was left), `dialog`, `busy` (the actions in progress, by key), `notice` (shown as a snackbar: a success goes by itself, an error stays until closed). **The backend is the truth**: after a write everything is read again (`refresh`), never patched. A view of something running reads it every second while it runs. Which folder the app works in is the backend's to say (`home/workspace`), so the app keeps nothing of its own about it.

## Look

**Every view is made of Material UI components and of diagrams**, with no stylesheet of its own beside what the diagrams need: layout by `Box`, `Stack` and `sx`. The theme (`@wwf971/react-comp-misc/mui/theme.js`, react-comp-misc's Material UI kit) gives the components the look of react-doc: the neutral colors of fumadocs (light and dark, following the system), its Geist font, dense controls (small buttons, fields, chips, tables), thin outlines instead of shadows (`Card` and `Paper` outlined), cards padded tightly (10 over, 16 beside, 14 under), so a card whose first line holds a button does not start with a gap. A resource has one face wherever it is named: the round mark of its kind, in a diagram (`card-icon`) and outside one (`ResourceIcon`: a title, a menu, a card). **A field and a button have one height** (`CONTROL_HEIGHT`, 32, in the theme), so they stand on one line wherever they meet: a folder field with its **Choose…**, a search beside buttons. A field in a row of buttons has no floating label (`SelectField isCompact`). Paths are never in a monospace font; a page keeps its height when something is chosen. **A time is always shown with the zone it was written in** (`timeShort`: `2026-11-10 23:38:30 +09`), read from the text itself, so it says the same on every machine.

### The icon

One folder per build target and per version in `db-migration/app/icon/` (`icon/{target}/{YYYYMMDD}`, the version named by its date, as electron-template keeps its own): `icon.svg` as drawn (a square viewBox, no font), and what `icon_derive.py` derives from it (`icon-1024.png`, `icon.ico`, `icon.icns`, `splash.bmp`). A target names the version it uses in `app-target.yaml`, and nothing else does: the build gives the executable its icon, and the pages are handed the svg of every target and show their own (the cover of the start, the header line). `icon/README.md` says how to add one; what each draws is in [The icons](dmt_impl_build.md#the-icons).

## Resizable panes

**Where two panes share an edge that a reader may want elsewhere, the edge is dragged** (`components/PanelSplit.jsx`, general purpose: it knows nothing of what its panes hold). It does what `PanelDual` of react-comp-misc does (`2025/react-comp-misc/src/layout/panel/PanelDual.jsx`), made for this app.

```text
<PanelSplit direction="row|column" first second
            sizeOf="first|second" size onSizeChange isRatio? sizeMin? sizeMax? otherMin? sizeDefault?
            gap? isResizable? isLive? label? />
```

- **One pane has the size, the other takes the room left.** The size is in pixels (the side panel, what a translation says), or with `isRatio` a part of the whole, so two panes keep their proportion when the window changes (the SQL beside the FetchXML). Limits are in pixels: the least and the most of the sized pane, the least of the other.
- **The size is the page's**, like the value of a field: the component reports the size a reader asked for (`onSizeChange`) and draws the one it is handed. The app keeps each size as an entry of the shape it was left in (`uiState.get`, `uiState.set`; [Remembered state](dmt_impl_config.md#remembered-state)), so a pane is as it was left the next time the app starts.
- **The edge looks like the other edges of the app until the pointer is on it**: no bar of its own. It can be taken a few pixels on either side, so two panes sharing a border need no gap; then a line shows on it.
- **While it is dragged, a line shows where the edge will be, and the panes change when it is released**, as the columns of a table do, so what the panes hold (an editor, a diagram) is laid out once. `isLive` makes the panes follow the pointer instead.
- Escape while dragging gives the drag up; a double click gives the default back (`sizeDefault`); with the keyboard on the edge, the arrows move it by a step (Shift: a larger one), Home and End to its limits.
- `isResizable={false}` leaves the first pane as large as what it holds, with no edge to take: the side panel folded to its rail, or lying over the page of a narrow window.

| where | edge |
| --- | --- |
| `App.jsx` | between the side panel and the page: the width of the side panel (`side.width`), which the tree of the panel is drawn to ([dmt_impl_ui_side.md](dmt_impl_ui_side.md)) |
| the tool sql2fetchxml | between the SQL and what it is written as, between the two and what the translation says; in a C# program, between its plan and the step chosen, and between its folder and the file shown ([The panes](s2f_impl_ui.md#the-panes)) |

## A page in two modes

**The page of a resource that has scenes of its own is shown in one of two modes**: its **overview**, its scenes filling the page under its head (`Page` `isFill`), the first; and its **details**, its sections, without the scenes. The switch stands at its top right before the buttons of the page (`PageModeSwitch`, the two modes from `pageModeListOf` with what each shows), and the mode is remembered for every resource of the kind (an entry of the remembered shape: `database.mode`, `mig-plan.mode`, `check-plan.mode`). The head is the same in both, so switching moves nothing above what changes. The page of a database ([The page of a database](#the-page-of-a-database)), the page of a migration plan ([dmt_core_mig_plan.md](dmt_core_mig_plan.md#in-the-app)) and the page of a migration check plan ([chk_impl_ui.md](chk_impl_ui.md#the-page-of-a-plan)) have it. A resource also read as a document has that as a third mode, *Document*, after the two (the check plan: [A resource read as a document](#a-resource-read-as-a-document)); its remembered entry lists it.

## Icons or a list

**Many things of one kind are shown as icons or as a list, as a file manager shows the files of a folder** (`ItemGallery`). The switch stands at the top right of the page before its buttons (`PageModeSwitch` with `viewModeListOf()`: *Icons*, *List*), and the mode is remembered (an entry of the remembered shape: `mig-plan-list.mode`, `check-plan-list.mode`). An icon says what a row says, read at a glance: its mark, its name, a badge of its state, a few dimmed lines of what it holds, at its bottom when it was saved; a thing that is a document is drawn as a sheet of paper (`look="document"`). The list is a `DataTable`, its widths kept per table. The migration plans and the migration check plans have it ([chk_impl_ui.md](chk_impl_ui.md)). **They stand in the order a person gives them** (`onReorder`): an icon dragged between two others, a row of the list by its handle (a `ReorderTable`), kept as the rank of each ([The order of a list](dmt_core.md#the-order-of-a-list)).

**Every list of things a person makes and names, whose order means nothing of its own, is put in order by dragging** ([The order of a list](dmt_core.md#the-order-of-a-list)): the connections, the databases, the migration plans, the migration check plans, the diagrams and the places they are imported from, the scopes of a holder (within their type), the queries, T-SQL texts and groups of sql2fetchxml. A list is a `ReorderTable` (or an `ItemGallery` given `onReorder`), and a drop is kept by `store.orderMove` (`src/store.js`): the neighbour the row went beside among its own siblings (`besideOf` of `src/list-place.js`: of its data folder, its type), asked of the api of its kind (`{kind}/move { id, before | after }`), the list shown in its new order at once and everything read again after; dropped beside a thing of another data folder or type it moves nothing, and a notice (`info`) says why. While a move is kept the handles are greyed out, saying so (`store.orderWhy`). The lists of sql2fetchxml go through the move of its tree (`sqlStore.rowMove`, [s2f_impl_ui.md](s2f_impl_ui.md#the-tree-of-a-conversion)). A list whose order means something (executions, actions run in order, layers, what is computed, the connections of a database) is not dragged.

## A resource read as a document

**A resource a person writes, read whole, is drawn as a document** (`DocumentSheet`): a sheet of paper on a grey ground, its title with its mark, a line saying what it is (its version and when it was saved; or when it was frozen and what from), a stamp when it is read only, what it says first, then its sections numbered as chapters (*1 Parameters*, *2 Table mapping*), the parts of a section numbered under them (*2.3*), a mark at the left edge of a part saying its tone (switched off, left out, an error). **A long one folds** (`isFoldable`): a section, or a part of one, by its title, and all of it by *Open all* and *Fold all* at its top; a folded section says beside its title how much it holds (`foldedNote`). Each foldable piece has a `foldId`; what is folded is kept by the sheet, or by its caller (`fold`, `onFoldChange`, the state of `document-fold-data.js`) to outlive it. Nothing on it is changed: what changes the resource is its page. Shown in a large dialog (`DetailDialog` `isLarge`) beside the resource's scenes, read only, or as a mode of its page. A migration check plan read whole, a version of it, the plan an execution froze or a report file holds ([chk_impl_ui.md](chk_impl_ui.md#a-plan-read-as-a-document)).

## Words that turn bold

**Words bold while they are chosen, current or shown keep one width** ([a principle of the app](dmt_core_principle.md#the-app)): bold letters are wider, so words turning bold push what follows them (the badge and the words after a name, the next segment of a path, the next tab) and shift back when another is chosen. `SteadyText` (`isBold`, `weight` 600 by default) lays the words over a hidden copy of themselves at the bold weight, in one cell of a grid: the box is as wide as the bold words always, and narrower than that the words end in an ellipsis. It is in the rows and the head of `TreeView` (the one shown), the path and the tool tabs of the header, the language menu, `BarChip` (active), the scope panel and the chips of groups, the steps of `StepDialog`, the path of zatelier-drawboard; the framework does the same in its path bar (the place shown), its tabs, the title of an icon node (the one shown, in the side panel and the landing pages) and the path of the states of its create panel. `frontend/tests/principle.test.mjs` fails on a `fontWeight` chosen by a condition outside `SteadyText`. The current item of a menu, drawn bold while the menu is open and never otherwise, changes nothing while it is seen.

## Scrolling sideways

**Something wider than its place scrolls sideways in a box of its own, and the scrollbar of that box is always in sight** ([a principle of the app](dmt_core_principle.md#the-app)): `components/SidewaysScroll.jsx`, general purpose.

```jsx
<SidewaysScroll sx? scrollSx? scrollRef? component? isOff?>…</SidewaysScroll>
<SidewaysBar scrollRef isOff? />    the bar alone, under a box scrolled sideways of one's own
```

Why it is needed: the box scrolled sideways (a table of many columns, `overflowX: auto`) is held by another that scrolls it up and down (the page, a dialog, a box of a fixed height around the table). A scrollbar is at the bottom of its own box; a box taller than the view around it has its sideways scrollbar out of sight, going up and down with the rows: seen at the end of the table only, gone when the reader scrolls back up. So the box keeps its own bar hidden (`SIDEWAYS_SCROLL_SX`), and a bar of the same width (a box as wide as what is scrolled, a real scrollbar of the platform) stands under it, `position: sticky` at the bottom of the view scrolling it up and down: in sight while any of the box is, right under its last row when that is in sight. The two are scrolled together; the wheel, the touchpad and the keyboard scroll the box itself, and the bar is hidden from a screen reader. Only shown when there is something to scroll (`isOff`: what the box holds is fitted). A platform whose scrollbars are drawn over their box (macOS) gets a bar of some height to show it in; a classic one (Windows) is the bar's height.

- `sx` is the frame (a border, a ground: the bar takes its ground, so what it stands over while it sticks is hidden), **never an overflow of its own**, which would hold the bar instead of the view around it; `scrollSx` is the box (its padding; `component`, a `pre` for code).
- **Where it is**: every `DataTable` (its `TableContainer` and a `SidewaysBar` in its outlined frame, so every table of every page and dialog), a logic expression drawn (`LogicDiagram`), a pipeline drawn (`EtlPipelineDiagram`), code in a message, the diagram of a project of zatelier-drawboard.
- **Not needed** where one box scrolls both ways and is no higher than its place (a `pre` of a `maxHeight`, a `CodeEditor` filling its pane, a pane of a fixed height): its scrollbar is at the bottom of what is seen of it.
- `frontend/tests/principle.test.mjs` fails on an `overflowX` of `auto` or `scroll` anywhere but `SidewaysScroll.jsx`, on a `TableContainer` without its `SidewaysBar`, and on an `overflow: 'auto'` whose `sx` sets no height, maxHeight or flex.

## Trees

**Where things stand in folders a person makes, they are drawn as a file manager draws them** (`components/TreeView.jsx`, general purpose: it knows nothing of what its things are). It follows what `TreeView` and `ItemTree` of react-comp-misc do (`2025/react-comp-misc/src/layout/tree/`, `src/app/side-list/`), made for this app and of Material UI. The queries kept of a conversion are such a tree in the side panel ([s2f_impl_ui.md](s2f_impl_ui.md#the-tree-of-a-conversion)); the files of a C# program are another, read only.

```jsx
<TreeView itemList selectedId onOpen onFolderOpen?
          foldedIdList onFoldedChange knownIdList? onKnownChange?
          title? action? isSearchable? searchPlaceholder? empty?
          iconOf? textOf? noteOf? badgeOf? titleOf? menuOf?
          onRename? canRename? onMove? canDrag? canDrop?
          tickOf? onTick? actionOf? isDimmedOf? isHeadSticky?
          isHeadFolder? isHeadFolded? onHeadFoldedChange? isHeadArrowShown? isRightClear? />
```

**The tree draws and says what the reader did; what it means is the caller's**, given as functions, so the same tree serves a place where things are only looked at and one where they are renamed and moved:

| | the tree | the caller |
| --- | --- | --- |
| what there is | `itemList: [{ id, parentId, name, isFolder? }]`, in the order things stand in their folder; the one shown elsewhere (`selectedId`) is marked | what a thing is, its mark (`iconOf`), a few words at the end of its row (`textOf`), a word or two right after its name in the place of those (`noteOf`: how it is joined to what is shown elsewhere, where a line drawn to the row ends) |
| opening | a click or Enter on what is no folder (`onOpen`); a folder folds and opens by its arrow, and with `onFolderOpen` its name opens it as a file's does | where that leads; which folders are folded (`foldedIdList`, `onFoldedChange`: it may remember them) |
| what appears new (`onKnownChange`) | a folder not among those it showed last (`knownIdList`), and not drawn since the tree was made, is folded at once (nothing opens for a moment) and said by `onFoldedChange`, unless it holds the one selected; what was open or folded stays so. The list said back is the folders there now, so one that goes and comes back is new again; with nothing kept (`null`) what is there is taken as it is | the folders it showed last, kept as the folds are; **one list per tree**: a tree takes what it does not show for gone (`treeFoldNewOf` of `tree-data.js`) |
| searching (`isSearchable`) | a field opened from the head line (its button, Ctrl/⌘+F, or `/` in the tree): what matches is lit in the names, what does not is left out, the folders of a match stand open whatever was folded, a folder that matches keeps what it holds; the count of matches beside the field; down goes into what was found, Enter opens the first match, Escape ends the search | nothing |
| renaming (`onRename`) | a name changed in its place: F2, or *Rename* of the menu; Enter or leaving the field says it, Escape gives it up | `onRename(item, name)`: what renaming is; `canRename(item)` |
| moving (`onMove`) | a thing dragged by its row (after a few pixels, so a click stays a click): a line shows where it would stand, over or under a row, or the folder it would go into is lit; a folded folder the pointer rests on opens; the tree scrolls near its edges; Escape gives it up; nothing is said when it is dropped where it stands | `onMove(item, { parentId, beforeId, afterId })`: right before one, right after one, or the last of a folder (neither); `canDrag(item)`, `canDrop(item, { parentId, target, position })`. **How the order is kept is the caller's**: the queries keep a rank each ([s2f_impl_query.md](s2f_impl_query.md#the-tree-of-a-conversion)) |
| what can be done | a `⋯` button on a row under the pointer and the right button of the mouse open `menuOf(item)`; *Rename* is its first line when the tree renames. A line of the menu is done once the menu is gone, so a field it opens keeps the keyboard | the lines, each with what it does |
| ticking (`tickOf`, `onTick`) | a box before the mark of each row that answers one: ticked, not, or partly (a folder holding both); one that cannot be changed is greyed and says why under the pointer. A click on the box ticks; the row still opens as it does without boxes | `tickOf(item)`: `true`, `false`, `'some'`, `{ isTicked, why }`, or nothing for a row without a box; what ticking a folder means (`tickOfFolder`, `leafListUnder` of `tree-pick-data.js`) |
| the buttons of a row (`actionOf`) | at the end of the row, there whether the pointer is on it or not, the `⋯` of the row standing with them; a click on one never opens the row, and a drag never starts on one | the buttons (take it out, make one under it, remove it) |

The keyboard: the arrows move from row to row, right opens a folder and left folds it (or goes to its folder), Enter opens, F2 renames, Home and End go to the ends. Nothing is dragged while a search is on: the rows shown are not the order of the tree. What the tree draws from its things (`treeRowListBuild`, `matchRangeList`) is in `components/tree-data.js`, which draws nothing and is tested without a browser (`frontend/tests/tree.test.mjs`).

**Things chosen out of a tree** (`TreePick` of `@wwf971/react-comp-misc/mui/TreePick.jsx`, its sums in `tree-pick-data.js`): two panes of one height, each scrolling inside under a head that stays (`isHeadSticky`). On the left what there is, a `TreeView` with boxes, searched, a folder ticking everything under it; on the right what was chosen, a flat `TreeView` in the order the person puts it (dragged), each renamed in its place when a name is given there (`isRenamable`: the name it has in the tree stays said beside it) and taken out by its cross. **One taken out and chosen again goes back to the place and the name it had** (`chosenPlaceKeep`), so a tick undone, of one thing or of a folder, changes nothing; *Take everything out* starts anew. What a thing is, is shown by its **ⓘ** (`onLook`), never an eye, which reads as hiding and showing. The caller keeps `chosenList: [{ id, name? }]`, so what the panel starts with is whatever the caller puts in it (the thing of the page that asked); it says why a thing cannot be chosen (`whyNotOf`), what is chosen with a thing (`goesWithOf`: what it names), and the words and marks of both sides. Used where a pack of Migration check input is prepared and where one is read ([Packs and Excel](chk_impl_input_ui.md#packs-and-excel)); the panel managing what that tool holds is the left pane alone, a `TreeView` with boxes and buttons ([Managing everything](chk_impl_input_ui.md#managing-everything)). **The panel preparing a pack (`PackExport` of `PackPanel.jsx`) writes what was chosen another way where its adapter says one (`plain`: here YAML files of their own, [dmt_impl_pack.md](dmt_impl_pack.md#yaml-files-instead-of-a-pack))**: the two ways are a switch at its top (*Written as*, `PageModeSwitch`: a way that cannot be taken greyed, saying why); chosen, the panes give room to the list of the files under them (one row a thing chosen: its name, and the name of its file in a field, a name refused said in its row; `plainFileList` of `pack-plain-data.js`), which stands where the fields of the pack's name stood, so what is under it does not move, and the box locking a pack is greyed, saying why.

**A tree may be one folder of something larger** (`isHeadFolder`): its head line is then a folder holding the whole tree, its title read as a name (*Queries*), and a click on it folds and opens the tree, which the caller keeps (`isHeadFolded`, `onHeadFoldedChange`); what it holds stands one step in, and folded, the head is marked when the one shown is inside. Without its arrow (`isHeadArrowShown={false}`) the fold is drawn by what holds the tree, an `IconTree` on its fork; `treeHeadMarkOf` says where the mark of the head is, for the line drawn to it.

**The words of a row are its name, its badge and what is said after them, and they never lie over each other.** They stand in one box as long as they are (`data-tree-anchor`, where a line drawn to the row ends); narrow, what is said after the name (`noteOf`, or `textOf` with `isRightClear`) gives way first, then the name, each with an ellipsis, the badge keeping its room, and the box clips what is left. The name is never shrunk while what follows has room to give: a name shrunk by a fraction of a pixel shows an ellipsis though its words fit.

**A tree that lines come to from the right** (`isRightClear`: the trees of the side panel, whose dashed lines run along its right edge) keeps the right end of its rows free, so a line never runs through a word or a button on its way to the words it ends at ([a principle of the app](dmt_core_principle.md#the-app)): the few words of a row (`textOf`) stand right after its name, the buttons of a folder head (search, the caller's `action`) right after its title, both part of the words the line leaves from; and the `⋯` of a row takes no room of its words, standing over the right end of the row while it shows, on the ground of the panel (`background.default`).

## Icon trees

**Things in a hierarchy that a reader finds by their marks are drawn as marks joined by lines** (`components/IconTree.jsx`, general purpose; its layout, without React, `components/icon-tree-data.js`, tested in `frontend/tests/tree.test.mjs`). It is a still diagram of the card diagram framework: a node per item, drawn as the caller says (`nodeOf`, an icon node for the side panel), a level one step right of its parent, a line down from the parent and into each child. The side panel is one ([dmt_impl_ui_side.md](dmt_impl_ui_side.md)).

```jsx
<IconTree itemList nodeOf width foldedIdList onFoldedChange knownIdList? onKnownChange? focusId?
          isSlant? isFoldable? option? slotOf? diagramFinish? onNodeClick? labelOf? />
```

```text
◯ Root
⊟──◯ A            straight branches (isSlant: false, the default); isSlant: into the child at 45°
│   └──◯ A1
⊞──◯ B            folded: what it holds is not drawn, and B stands in for it (marked when the one shown is inside)
•──◯ C            foldable but holding nothing: a dot, not a box
⊟──🗀 Things 🔍    a slot (item.slot): a box the caller fills (slotOf), measured, its branch stopping at the edge of its mark
      🗋 one
```

- **Which item has a fold**, the first that says something deciding: (1) its own `isFoldable`, true or false: the only one acting on an item holding nothing, where true draws a dot; (2) `isDescendantFoldable` of its nearest ancestor saying it, for every item under that one; (3) `isFoldable` of the tree (default true). (2) and (3) act only on items holding something (a slot always does); a root has no fork, so no fold. A fold stands on the fork of its item: where the branch leaves the line coming down from the parent.
- **The places are a function of the items and of what is folded**, never of the one shown: its mark is larger, and its node moves left so the middle of the mark stays; a branch ends at that middle, under the mark. Siblings share one step, wider (`foldIndent`) when one of them has a fold or a dot, so the branch is seen past it.
- **An item may be a compact row** (`isCompact`, the icon node's `isCompact`: a smaller mark, its words on one line): lower (`option.compact.row`), the middle of its mark nearer its left (`option.compact.markMiddle`), and never moved when shown, its mark keeping its size. A step is the tree's from the middle of the parent's own mark, so under a compact mark the children stand as far from the line coming down as under any other; a slot that is compact has its head where a compact mark would be. The side panel draws its kinds as icon nodes and everything under a kind as compact rows.
- **A slot may stand without a branch** (`slot.isBranchless`: what fills it has no head for a branch to enter, the rows of a file tree straight under their parent): no fork and no fold of its own, placed as any slot (its rows where the marks of its siblings would be), folded with its parent. The side panel's file trees under the kinds are such slots.
- **The room at the right (`option.rightRoom`) is a lane no node and no slot reaches into**: the caller draws its lines there (the trunk of the dashed uses of the side panel), and a row of a tree in a slot ends where the nodes end.
- **Items that appear new start folded** (`knownIdList`, `onKnownChange`), as in a TreeView: kept track of are the items with a fold or a dot (a dot that comes to hold something is no new item), folded only what has a fold, never what holds `focusId`.
- **What is not of the tree is the caller's**: `diagramFinish(diagram, layout)` adds lines between nodes (the dashed uses of the side panel), with the place of every row and its node.
- **What fills a slot may say where lines can end inside it** (anchors): the IconTree measures the rows of a TreeView in its slots (`data-tree-id`, the end of their words `data-tree-anchor`, the head `data-tree-head`) once a slot is laid out and again when what it holds changes (a folder folded, a search, a word changed, a font come), and hands them to `diagramFinish` as `layout.anchorById`, `{ id: { x, y } }` in the coordinates of the diagram. A line ends at an anchor as a `{ position }`: the side panel joins a row of one tree to a row of another this way ([dmt_impl_ui_side.md](dmt_impl_ui_side.md#the-tree-of-a-kind)).

## Lists picked and copied

**Lines a reader may want to send to someone are picked as files are picked in a file manager, and copied** (`components/LogList.jsx`, general purpose). What the conversion of a text says is such a list ([s2f_impl_ui.md](s2f_impl_ui.md#the-hints)); any log of lines is another.

```jsx
<LogList rowList rowKey renderRow textOf onRowOpen? summary? action? empty? />
```

| | |
| --- | --- |
| a click | picks that line, and opens it (`onRowOpen`: its place in a text) |
| Ctrl/⌘+click | adds a line to those picked, or takes it away; it is not opened |
| Shift+click | picks every line from the last one picked to this one |
| the keyboard | the arrows move (Shift: pick along), Ctrl/⌘+A picks all, Ctrl/⌘+C copies what is picked, Escape picks nothing, Enter opens |
| *Copy*, in the head line | what is picked, or every line when none is: one line of text each, as `textOf(row)` says it |
| the button at the end of a line, under the pointer | that line alone |

The head line says how many are picked (else `summary`, the caller's), and holds the caller's own buttons (`action`) after *Copy*. The lines are not selected as text by dragging over them: picking is what the pointer does there. `textCopy(text, element, said)` puts a text on the clipboard of the window an element stands in, and says so.

## Tags

**A thing says what it is by the ids of its tags; how a tag looks is declared once, in a registry** (`components/TagList.jsx`, general purpose). A line of a log, a problem, a row never carries the words or color of its badge, and nothing draws a badge by testing its words: a new tag is a line of a registry, and the thing given it shows it wherever it is listed.

```jsx
<TagList idList={['not-critical']} registry={{ 'not-critical': { label: 'not critical', tone: 'success', hint: 'what it means' } }} />
```

| | |
| --- | --- |
| `label` | the words of the badge, in English, drawn through `t()` |
| `tone` | `default`, `success`, `info`, `warning`, `error`: a color of the theme, the border and the words |
| `hint` | what it means, said under the pointer |
| a tag the registry does not know | drawn by its id, in the quiet tone: what a newer backend says is never lost |
| `tagCountText(rowList, tagListOf, registry, translate?)` | how many rows carry each tag, for a summary: *7 not critical* |

The registries are the domain's: the problems of a conversion have `PROBLEM_TAG`, and the kind of an error is a tag of `KIND_TAG` drawn in the same place ([s2f_impl_ui.md](s2f_impl_ui.md#the-hints)).

## Pieces

**The views are made of a small set of common pieces, and the pieces are made of Material UI.** Material UI stays the base: it has every control the app needs, one theme gives all of them the look of react-doc, and nothing else would have to be learned or styled twice. Shared base components live together in react-comp-misc's Material UI kit, `@wwf971/react-comp-misc/mui` (`2025/react-comp-misc/mui/`, until 2026-12-02 this app's `src/components/`), which takes what it needs of this app through `src/kit-host.js` (`@react-comp-misc/mui/README.md#the-host`): `index.jsx` includes `DataTable`, dialog frames and page controls; `FormFields.jsx`, `NameTag.jsx` and `BlockMap.jsx` hold the other reusable controls. Domain views and diagram-framework adapters stay in their own folders. A view does not reach for Material UI where a piece exists: shared behaviour and translations are decided once.

| Piece | What it is |
| --- | --- |
| `Page` | a page: the mark of its resource, title, badges, a sentence, its actions; with the `path` of its resource, the button renaming it (`RenameButton`); `sub`: what stands under the title before the sentence (the version of a document read, and what saves it). **Its head (the title with its marks and badge, `sub`, the actions) stays while the page scrolls** (`StickyHead`); the sentence scrolls with what it holds |
| `StickyHead`, `useStuck` | the head of a page or a pane kept at the top of what scrolls (`position: sticky`, the page's background, `gutter`: the side padding of its box it covers too), of one height whatever happens, with a line under it once something has gone under it (`useStuck`: a mark of one pixel before it, watched leaving the view) |
| `TitleLine` | the title of a page or a pane with its icon: the icon a column of its own, centred on the first line of the title; the title, its marks and its badge after it, **a wrapped line starting where the title starts, never under the icon** (`Page`, the work pages of SQL to FetchXML) |
| `HeadLine` | a head: what it is and its actions; **the actions stand at the right while the title keeps a room of its own (`titleRoom`, 360 px), else they go to a line of their own under it**, rather than squeeze the title into a narrow column |
| `Section` | a part of a page under a heading, with a sentence and actions |
| `FilterChipSet` | filters among a few kinds of a thing, **several chosen at once** (the outcomes of the rows of a check): a small chip each with its word and its count (in the kind's color when not zero), *All* first (none chosen is every kind). A filter, never a figure: counts a reader chooses rows by are these chips, not tiles |
| `PartCard` | a card saying one thing of a resource: a title, what can be done with it at the right, what it holds |
| `CardColumns` | responsive independent card columns with uniform 12px gaps; distributes cards by row index, without sharing row heights. Used on connection, API, pool, database and migration plan card groups, including API/pool lists. Narrow layouts restore the original single-column order |
| `DataTable` | rows in columns (`columnList: [{ key, title, render?, isNum?, isNoWrap?, widthSample? }]`), rows clickable and chosen; a number, a header and a column said `isNoWrap` (a time, a word) are never broken; a column given a `widthSample` (a text as wide as the widest it holds) is never narrower than it ([Columns that keep their width](#columns-that-keep-their-width)). **Its columns are resized by dragging the border between two headers**, as the folder view of react-comp-misc does (`2025/react-comp-misc/src/layout/folder/`, `comp_folder.md#column-width-resize-behavior`): only the dragged border moves, the columns on both sides of it keep their widths and the last column, which fills the table, gives or takes the difference, so the table never grows past its box (a table whose columns need more than its box already, and scrolls sideways, has nothing to fill: there the dragged column alone changes, never wider than the box); while dragging only a line shows where the border will be, stopping at the least width of a column and following the mouse again when it comes back, and the widths change on release; the border is taken a few pixels on either side of it, and a press that moves nowhere changes nothing. The widths are kept per table (`tableId`), and a double click on a border gives them back to the table. A table wider than its box scrolls sideways with its scrollbar in sight wherever it is scrolled up and down ([Scrolling sideways](#scrolling-sideways)) |
| `ReorderTable` | <a id="reorderable-tables"></a>a `DataTable` whose rows a person puts in order (`components/ReorderTable.jsx`; `onReorder(nextRowList, { row, from, to })`: the row moved and where it now stands, so an order kept elsewhere, by ranks, is told the neighbour it went beside; `labelOf(row)`, `disabled`). Each row gets a drag handle beside up/down buttons. While dragging, the row dims and a line shows where it will land; it lands on release, Escape cancels without closing a dialog around it. Near the top or bottom 48px of the nearest scrolling area (or the window), that area scrolls by itself: faster the closer the pointer is to (or past) the edge, accelerating up to 3× while held there, in whole pixels so slow scrolling never stalls. The handle also moves its row with the arrow keys. `listMove` and `edgeScrollSpeed` are exported for reuse and tests |
| `ResourceLink`, `ResourceLinkList` | a resource named anywhere (a cell, a card, a sentence): its mark and its name, opening it. By its path, so every kind is drawn and opened the same way |
| `ResourceIcon` | the mark of a kind of resource, with a dot for its state |
| `ExampleMark`, `ExternalMark`, `NameCell` | the mark of an example resource (dashed), of one opened as External from its file (solid, the file under the pointer), and a name with either for a cell of a list ([Example resources](#example-resources), [Resource files](#resource-files)) |
| `StatusChip` | a state in a word and a color |
| `KeyValue` | pairs: a label, a value |
| `StepDialog`, `ChoiceCards` | a thing made as a questionnaire (`components/StepDialog.jsx`): one question a step in a dialog of one height, a bar of segments at its top (how many steps, which one, which are answered; an answered one gone back to by a click), Back and Next (each greyed out with why: what the step lacks, nothing before the first), the last step making it; only *Cancel* and Escape close it (a click beside it would lose every answer). `stepList: [{ id, label, title, lead?, body, isReady, why? }]`, the steps of the path the answers so far lead along. `ChoiceCards`: one answer among a few as cards (`optionList: [{ value, label, description, icon?, isDisabled?, why? }]`), a card that cannot be chosen saying why on itself |
| `ActionButton` | a button with an icon, busy while its action runs (`busyKey`); greyed out, **its reason** (`disabledWhy`, a text or lines) under the pointer, held by a box around it that takes the pointer and the focus (`WhyDisabled`); `isCompact` is 24px high for in-table actions such as Bind, without changing normal 32px toolbar controls |
| `SelectField` | a choice of one from a list (`optionList: [{ value, label, disabled?, searchText? }]`); with a word for nothing chosen; compact in a row of buttons. <a id="a-list-searched-where-it-opens"></a>**A list of many things is searched where it opens**: from 8 options up (`SELECT_SEARCH_FROM`; `isSearchable` says otherwise) **a search field stands at the top of the dropdown**, with the keyboard at once, and stays there while the list scrolls under it. Typing leaves the options holding every word (in their label; in `searchText` when the label is no text: `optionShownList` of `name-match.js`), the words typed marked; Enter takes the first one left, the down arrow goes into the list, Escape empties the field, then closes. So every dropdown of tables, columns or options is searched with no code of its own: a view hands its options to `SelectField`, never to a select of Material UI |
| `SearchField` | the field a list is searched in: a magnifier, the words typed, a cross taking them away; Escape empties it before it goes on to what it stands in |
| `FactTileGrid`, `FactTile` | the few basic things of something as tiles alike, beside each other (`components/FactTile.jsx`; `caption`, `icon`, `tone`, `main`, `sub`): the same frame and height, a small word saying what each is, its value on two lines at most (whole under the pointer: `title`), a line under it. With `onClick` the whole tile is a button opening what changes its value, a pencil at its right (`actionLabel`). The four basic things of a check action ([chk_impl_ui.md](chk_impl_ui.md#the-forms)) |
| `LogicEditor`, `LogicDiagram` | a logic expression ([dmt_impl_logic.md](dmt_impl_logic.md)) edited as groups (*All of*, *Any of*, *Not* of one item, nested, a rule at the left of each level) whose leaves the caller draws (`renderLeaf`, `leafNew`), and drawn as cards: the leaves at the left, a card of each operator, what holding means at the right (`leafCardOf`, `result`) |
| `FormDialog`, `NameField`, `CheckList`, `FolderField` | a form over the page and reusable fields (`components/`); create/edit forms keep their footer confirmation and cancellation. `titleAction`: what is done to the thing the title names (rename it, remove it), right after its name |
| `NumberField` | every number of a form: dragged sideways, typed, stepped by − and +, kept on its step and bounds, empty where a default stands in grey (`isEmptyAllowed`), a Cancel under it while dragged ([Numbers](#numbers)) |
| `DetailDialog` | tables, option sets, data-item versions and canvas-change popups share a top-right header for close, refresh and applicable actions; no footer controls. The header stays outside the scrolling content, wraps on narrow screens, and retains Escape/backdrop dismissal. `isLarge`: nearly as large as the window (32px around it), for a resource read whole (a plan as a document or as its scenes) |
| `ItemGallery` | many things of one kind as icons or as a list (`components/ItemGallery.jsx`; `mode: icon \| list`, `tileOf(item) → { title, isExample?, mark?, badge?, lineList?, foot? }`, `columnList` and `tableId` of the list, a `DataTable`): **icons** in a grid of tiles at least 228px wide, each a button (Enter, Space); `look="document"`: each a sheet of paper with a folded corner and the lines of a page, for what is a document; the switch is `PageModeSwitch` with `viewModeListOf()` ([Icons or a list](#icons-or-a-list)) |
| `DocumentSheet`, `DocumentSection`, `DocumentPart` | a resource read as a document, read only (`components/DocumentSheet.jsx`): a sheet of paper (its title, a mark before it, a line of what it is, a stamp at its top right, what it says first), numbered sections, parts numbered under them (2.3) with a mark of their tone at their left edge, folded one by one or all together (`isFoldable`, `foldId`) ([A resource read as a document](#a-resource-read-as-a-document)) |
| `Empty`, `TwoLine`, `Bar` | a place with nothing yet; a value and a word on it; progress |
| *(in dragged widths)* | a cell of a `DataTable` whose widths a reader gave is cut where its column ends, and a line not broken ends in an ellipsis: what does not fit never draws over the next column. A cell's own content still wraps where it can (chips side by side in a wrapping row spaced by a `gap`: a `Stack` does so by itself, the theme setting `useFlexGap`) |
| `sizeText` | a size of bytes in a few characters (B, KB, MB, GB): what a file, an export or a log holds |
| `CellFill`, `countPad` | what a cell shows for a while (a progress) as wide as its cell, never widening its column; a count done padded to the digits of its total, shown with digits of one width ([Columns that keep their width](#columns-that-keep-their-width)) |
| `RowActions` | the buttons of a row of a table, each kind in a place of its own kept in every row, empty where the row lacks it (`slotList: [{ key, node, width? }]`, the main action last), so a button stands at the same place down the column and the column keeps one width; a click on a button stays in it, one on an empty place goes to the row |
| `BlockMap` | many things of one kind as blocks in their states ([Block maps](#block-maps)) |
| `PanelSplit` | two panes with the edge between them dragged ([Resizable panes](#resizable-panes)) |
| `PageModeSwitch` | the two modes of a page of a resource at its top right, *Overview* (its scenes filling the page) and *Details* (its sections), and a third of its own when it has one, with what each shows under the pointer (`components/PageModeSwitch.jsx`, `pageModeListOf`; [A page in two modes](#a-page-in-two-modes)) |
| `SteadyText` | words whose weight follows a state, laid over a hidden copy of themselves in bold in one cell: as wide bold or not, an ellipsis when narrower (`components/SteadyText.jsx`; [Words that turn bold](#words-that-turn-bold)) |
| `SidewaysScroll` | a box scrolled sideways whose scrollbar stays at the bottom of the view around it, wherever that view is scrolled (`components/SidewaysScroll.jsx`; `SidewaysBar` alone under a box of one's own, as `DataTable` does) ([Scrolling sideways](#scrolling-sideways)) |
| `TreeView` | folders and what they hold, as a file manager draws them, searched, renamed in place and put in order by dragging ([Trees](#trees)) |
| `IconTree` | marks joined by lines, a level one step right of its parent, folds on the forks; an item may be a slot another tree fills ([Icon trees](#icon-trees)) |
| `LogList` | lines a reader picks as files are picked, and copies ([Lists picked and copied](#lists-picked-and-copied)) |
| `TagList` | the tags of a thing as small badges, drawn from a registry by their ids ([Tags](#tags)) |
| `CodeEditor` | a text of code written or read, its words colored by what they are (SQL, XML), in the colors of the theme, light and dark: `value` and `onChange` like a field; `problemList` underlined where each stands; `selection` to go to a place; `onSave` for Ctrl/⌘+S. It is CodeMirror 6 (`components/CodeEditor.jsx`) |
| `MessageThread`, `MessageContent` | what was asked and what came of it ([The messages](#the-messages)) |
| `NameTickList` | many names of which some are ticked (`components/NameTickList.jsx`; `itemList: [{ id, name, sub?, note?, badge?, isDisabled? }]`, `valueList`, `onChange`): a search of both names with the words typed marked, kinds to show alone (`filterList`), *Tick those shown* and *Untick those shown* acting on what the search and the filter leave, one height whatever is typed, and past 300 rows the rest said, not drawn. What its search computes is `components/name-match.js`, read without a browser. The tables of a new migration plan, the tables added to a scope |
| `NameTagSearch`, `Highlight` | many names as tags under a search, in a fixed number of rows; optional generic badge and filter slots. The search, a compact filter (as wide as its words), the count and the actions share one row, wrapping only when narrow. Option sets show explicit global/local badges and a type selector ([The page of a database](#the-page-of-a-database)) |
| `DiagramStill`, `DiagramScenes`, `DiagramView`, `DiagramEdit` | a diagram of the card diagram framework ([The diagrams](#the-diagrams)); a still one given a `frame` (its top left corner, fixed) does not move when a card of it grows (the mark of the one shown) |
| `InstanceCover` | the cover of a window that does not write the data folder while another one does: half transparent over the whole window, a click making this one the one that writes ([Several windows on one data folder](dmt_impl_config.md#several-windows-on-one-data-folder)) |

A text handed to a piece is drawn in the language of the app ([Languages](#languages)). Material UI is used directly for layout (`Box`, `Stack`), for words (`Typography`), and for a control no piece wraps yet; a control used a second time in the same way becomes a piece. **A `Stack` spaces what it holds by gaps** (`MuiStack` `useFlexGap` of `theme.js`), never by a margin on each item, so a row that wraps starts its next line where the first starts; a row laid out with `Box` uses `gap` (`columnGap`, `rowGap`) for the same reason.

### Columns that keep their width

**A table does not move while something in it runs.** A `DataTable` is laid out by what its cells hold, so a cell whose text changes every second (a progress saying which table it reads, a count going from 9 to 10) would widen its column, narrow the others and break their lines again at each step. So:

- **a column whose cells change says how wide it gets**: `widthSample`, a text as wide as the widest it holds (a time: `0000-00-00 00:00:00 +00`; a count: `0000`), set unseen under its header with digits of one width; the column is never narrower, whatever its cells hold at the moment (never read, a time, a progress). A time in such a column is shown with digits of one width too (`fontVariantNumeric: tabular-nums`), so every time is exactly as wide as the sample and the digits stand in line down the column.
- **what a cell shows for a while fills the cell without widening it**: `CellFill` (a box of no width of its own, as wide as its cell); its texts end in an ellipsis.
- **a count that grows keeps its width**: `countPad(done, total)` gives the count done the digits of its total (figure spaces before it), shown with digits of one width, so `9/120` and `10/120` are as wide (the executions of the migration and of the migration check, the batches of a check action).
- **buttons in the rows stand in places of their own** (`RowActions`): every row keeps a place for each kind of button, empty where it lacks it, so the column has one width whatever a row holds or comes to hold (a canvas made by a scan brings its buttons with it), and a button stands at the same place down the table.

A reader who dragged the borders has fixed the widths ([Pieces](#pieces), `DataTable`): there a sample changes nothing, and what does not fit ends in an ellipsis.

## Packaging and delivering

How the app is built into its executables (the build targets, the packages, the command), what a build holds, and how a build is sent to the test machine are a document of their own: [dmt_impl_build.md](dmt_impl_build.md).
