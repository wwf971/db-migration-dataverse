<!-- The Electron app: its start, its shell, its tools, the path system and the diagrams its pages are made of, its look. Parent document: dmt_impl.md -->

# The App: Design

The app is a client of the http transport ([Transports](dmt_impl_api.md#transports)), like any other: it adds no logic of the migration. Its renderer is a page a browser opens as well.

**Before writing new UI, check whether a general-purpose component already does it.** What you need → the component(s) to use (in `src/components/` unless said otherwise; each is described in [Pieces](#pieces)):

- the page of a resource and its parts → `Page`, `Section`, `PartCard`, `CardColumns` (cards in columns)
- rows in columns, with resizable column widths → `DataTable`; rows a person puts in order → `ReorderTable`
- a form to create or edit something → `FormDialog` with `NameField`, `SelectField`, `CheckList`, `FolderField`, `FormStack` ([The forms](#the-forms))
- a popup showing details (a table, an option set, a version) → `DetailDialog`
- naming a resource anywhere (a cell, a card, a sentence) → `ResourceLink`, `ResourceLinkList`, `ResourceIcon`, `NameCell`; renaming it → `RenameButton`
- a state, label/value pairs, progress, an empty place → `StatusChip`, `KeyValue`, `Bar`, `Empty`
- a button running an action → `ActionButton`; several actions behind one icon → `ActionMenu`
- many things of one kind, each with a state (tasks, connections) → `BlockMap`, with the domain in `src/blockmap/block-data.js` ([Block maps](#block-maps))
- two panes with an edge the reader drags → `PanelSplit` ([Resizable panes](#resizable-panes))
- folders and what they hold (searched, renamed, reordered by dragging) → `TreeView` ([Trees](#trees))
- things in a hierarchy drawn as marks joined by lines, folded on their forks (the side panel) → `IconTree`, which can hold a `TreeView` as one of its items ([Icon trees](#icon-trees))
- lines a reader picks and copies (a log, hints) → `LogList`; a text put on the clipboard → `textCopy`
- small badges saying what a thing is besides its state (*not critical* on a warning) → `TagList`, with a registry of the tags ([Tags](#tags))
- code written or read (SQL, XML, C#) → `CodeEditor`
- many names as tags under a search → `NameTagSearch`, `Highlight`
- a time shown → `timeShort`
- the result of a button → a message (`store.messageSend`, drawn by `MessageContent`), never an alert ([The messages](#the-messages))
- a diagram → `DiagramStill`, `DiagramScenes`, `DiagramPan`, `DiagramView`, `DiagramEdit` of `src/diagram/DiagramHost.jsx` ([The diagrams](#the-diagrams)); a card or arranger that is missing is added to the framework, not drawn in the app
- something remembered of how the app was left (a pane size, a fold) → `uiState.get/set` ([The store](#the-store))

When none fits, Material UI is used directly; a control used the same way a second time becomes a component here.

**What the top level shows is structure.** A page says what a resource is and how it hangs together with the others: the landing page is a canvas of every resource by what hangs together, the side panel is the tree of every resource with the one shown marked, a canvas and the migration schema are viewports of scenes. What is typed (a new connection, the options of a plan, a secret) is a form one level below, a dialog opened from a button or from a node of a diagram ([The forms](#the-forms)).

**Nobody starts from a project.** The app opens on the resources ([dmt_core.md](dmt_core.md)): API systems, connections and pools, databases with their canvases, migration schemas, plans, executions, diagrams. The folder they lie in (the backend's project, [dmt_impl_project.md](dmt_impl_project.md)) is a place, not a resource: the app works in the one worked in last, or makes one in the data folder (`home/workspace`), and another folder is a line of the menu of the header.

```text
┌ header line: ▣ ◧ ← → ↑ ───── ( Overview › Databases › Legacy ›3 ) ───── + ⟳ ⋯ ● ┬ ─ ▢ ✕ ┐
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
main/app/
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
    src/theme.js        the theme of Material UI: the look of react-doc (#look)
    src/api.js          apiCall(name, param): POST {backend}/api/{name} with X-Dmt-Token
    src/target.js       the build target the page runs as: its name, its icon, its tools
    src/tool.js         the tools of the app, each with its root in the path system (#the-tools)
    src/resource.js     the kinds of resources (icon, tone), paths, the graph of a project
    src/store.js        AppStore: the workspace, its graph and lists, the path and its history, the dialog
    src/sql2fetchxml-store.js   the state of the tool SQL to FetchXML: the text written, its translation (a FetchXML query, or a C# program)
    src/components/     shared UI: dialogs, fields, DataTable, name tags and block maps (#pieces)
    src/diagram/        the card diagram framework of react-doc drawn in the app (#the-diagrams)
    src/graph/          the diagrams of the resources: the overview (graph-diagram.js), the side panel
                        (side-diagram.js) (#the-resource-graph)
    src/blockmap/       domain data for block maps: execution tasks and pool connections (#block-maps)
    src/i18n.js, i18n-ja.js   the languages (#languages)
    src/view/           Header, Side, Overview, Message, Api, Pool, Database, Connection, Schema, Canvas,
                        Plan, Execution, Dialog, Sql2FetchXml, Sql2FetchXmlDialog
  script-build/         run-build.js, the build targets read, electron-builder configs per package (dmt_impl_build.md);
                        what sends a build to the test machine stands beside the repository
```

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

`npm install` in `main/app` (its own `node_modules`, not the hoisted workspace's: one React, one emotion), `npm run build:frontend`, then `npm start` (or `electron .`) runs the built renderer; `npm run dev` loads the vite server (`npm run dev:frontend`, port 45310). A link to the doc page (localhost) opens in a window of the app, the sign-in page of Microsoft in a small one, any other in the browser.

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

**The app holds several tools, each a user interface of its own over the same backend, workspace and configuration.** One is shown at a time, and a switch in the header line goes from one to the other, each where the reader left it.

| tool (`src/tool.js`) | root | what it is |
| --- | --- | --- |
| `migration` | `/` | the resources of a migration: everything else this document describes |
| `sql2fetchxml` | `/sql2fetchxml` | a SELECT statement written as a FetchXML query, T-SQL beyond one query written as a C# program, and the queries kept ([s2f_impl.md](s2f_impl_ui.md)) |

- **A tool is a root of the path system.** Its resources are the graph below its root, in the one form of `project/graph`, so the path bar, the side panel, the history and renaming work for every tool with no code of their own. The tool shown is the one the path is of (`toolOfPath`).
- **Which tools an executable holds is its build target's to say** ([Build targets](dmt_impl_build.md#build-targets)): `DbMigrationTool` holds both, `Sql2FetchXml` the second alone, and then shows no switch. A tool looks and works the same in either.
- **A tool reads only its own resources**: an executable holding the SQL tool alone asks nothing of the migration.
- A new tool: an entry of `TOOL` with its root, a graph of its resources from the backend, its pages under that root (`App.jsx`), what **+** of the header makes in it, and its name among the tools a target may hold (`script-build/app-target.js`).

## The header line

**The title bar of the window is the page's, and holds the controls of the app** instead of a title (`view/Header.jsx`). The window has no title bar of the system (`titleBarStyle: hidden`); the buttons of the window stay the system's, drawn over the right end of the line on Windows (`titleBarOverlay`, in the colors of the line, following light and dark) and at its left end on macOS. The line is what the window is dragged by; its controls are not (`-webkit-app-region`). It leaves the room of the window's buttons free, as the system reports it (`env(titlebar-area-…)`), with a floor per platform.

| | |
| --- | --- |
| left | the icon of the executable (the landing page of the tool shown), the switch between [the tools](#the-tools) when it holds several, the side panel shown or hidden (remembered; its width is dragged at its right edge), back, forward, up |
| middle | the path |
| right | **+** something new of a kind (the forms), everything read again, the messages (a red dot while a thread ended in an error), **⋯** the menu of the app (the folder of the resources shown, another folder, *Settings…* of the workspace ([dmt_core_config.md](dmt_core_config.md): every key, its value and the layer it came from, the layers of the stack), the remembered layout, the example), the state of the backend, and nearest the buttons of the window the language: a button naming it, with the list of the languages under it |

Its height (40) and its colors are written twice, in `Header.jsx` and in `electron/main.js`, which draws the buttons of the window to match.

## The path system

**Every resource has a path, and the path is the route.** The paths are the backend's (`project/graph`, [The resources as a graph](dmt_impl_project.md#the-resources-as-a-graph)): `/` the overview, `/api/{id}`, `/connection`, `/connection/{id}`, `/pool/{id}`, `/database/{id}`, `/database/{id}/canvas/{id}`, `/mig-schema/{id}`, `/mig-plan/{id}`, `/mig-exec/{id}`, `/diagram/{id}`. A path names a resource or the collection of a kind, and the hash of the page is the path.

The path in the middle of the header line is the bar over the scenes of a diagram (the path bar of the switch layer: `@react-doc/.../card-diagram-flexible-switch.md`), for resources: one button per segment, named by the resource; the chevron before a segment lists what stands beside it, the one after the last what stands below, with their icons and states. The history is the store's (`historyList`, `forwardList`), so back and forward are known to be possible before they are pressed. A canvas, a migration schema, a plan, an execution and a diagram of scenes have a path system of their own inside their page, for their scenes: the header says which resource, the bar of the viewport which scene of it. The paths of another tool stand under its root (`/sql2fetchxml/query/{id}`: [As resources](s2f_impl_query.md#as-resources)).

| path | what its page shows |
| --- | --- |
| `/` | [the overview](#the-overview), the landing page: the basic resources in blocks, the lines of what uses what |
| `/database`, `/connection`, `/pool`, `/mig-schema`, `/mig-plan`, `/mig-exec`, `/diagram` | the resources of a kind (without the example when the config hides it), and the button making one |
| `/api`, `/api/{id}` | the API systems, built in: what each is, whether a driver speaks it, what the tool does through it, the databases and connections of it |
| `/database/{id}` | [the page of a database](#the-page-of-a-database) |
| `/database/{id}/canvas/{id}` | [a canvas](#canvases) |
| `/connection/{id}` | where and as whom, the sign-in and the secrets (stored or missing, never shown), the options, the databases reached through it (and a new one made from here, bound to it), each a card with the button of its form; under them the activity of the connection, where a test is a [message](#the-messages). A connection of a Microsoft account is signed in from here (a dialog shows the code and opens Microsoft's page, and goes on when the person is through) and its environment chosen from those the account sees ([Signing in](dmt_impl_connection.md#signing-in-with-a-microsoft-account)) |
| `/mig-schema/{id}` | its two databases and the readings frozen of each (frozen again on request); the scenes of its maps (the frozen tables of both sides, a line per table map, a pair opening its columns); the table maps as a tight list, a map opening its columns in a dialog where each column's process is chosen; the option set maps; its problems; the diagrams attached ([dmt_core_mig_schema.md](dmt_core_mig_schema.md#in-the-app)) |
| `/mig-plan/{id}` | the scenes of its actions (groups by their dependencies, a batch group a heatmap; a group its actions; an action its operator nodes); its tables by rank, options, manual actions, problems, versions; derive again, execute ([dmt_core_mig_plan.md](dmt_core_mig_plan.md#in-the-app)) |
| `/pool`, `/pool/{id}` | the pools; a pool: the database it reaches, its workers, the executions working through it, and its connections as a [block map](#block-maps) in the state its last test found them (a block opens its connection); test all, add accounts at once |
| `/mig-exec/{id}` | its state and why; run, pause, exit; the accounts bound for the next run (a form, while no run goes); a manual action waiting; the scenes of its plan coloured by the state of each action, live while it runs; the counts; the conflicts and failures by table; the runs with what each was bound to ([dmt_core_mig_exec.md](dmt_core_mig_exec.md#in-the-app)) |
| `/diagram/{id}` | the diagram drawn by its format; the state of its import (found, changed, missing, not found: drawn from what it took, relinked, kept as held); what it explains. Every page of a resource shows the diagrams attached to it, folded ([dmt_core_diagram.md](dmt_core_diagram.md)) |

## The diagrams

The diagrams of the app are **the card diagram framework of react-doc's package cloud-dev-vis**, bundled from its source (`@react-doc` in `vite.config.mjs`: the checkout found by the app's configuration: `DMT_REACT_DOC`, then `reactDoc.pathCandidateList` ([where react-doc is](dmt_impl_config.md#where-react-doc-is))), not drawn again: the same cards, routes and arrangers as on a doc page, and the scenes of a database are the very ones the migration schema draws.

```text
src/diagram/DiagramHost.jsx
  DiagramHost        what a diagram is drawn inside. The components of the framework ask the page for a
                     few services (the registry of the page's components, the state kept across mounts,
                     find in page); the app has no page and answers that there are none, which each of
                     them takes: a diagram of the app is made of the kinds of its registry alone
  DiagramStill       a diagram without a canvas (DiagramStatic of the framework): the side panel. As large as what it draws; with isFit, scaled down to its place
  DiagramScenes      many scenes in one viewport with their path bar (SwitchViewport): a canvas made by a
                     scan, the schema
  DiagramPan         the scenes of a provider on a canvas filling its place, with no path bar: a page that
                     is a diagram, whose own controls switch its views (the overview)
  DiagramView        one diagram on a canvas a reader pans and zooms: what a person drew, only looked at
  DiagramEdit        one diagram in the visual editor of the framework (DiagramVisualEdit, as a block of a
                     doc page has it in its edit mode): a canvas of a person. The bar of the editor (unsaved
                     or not, undo, redo, add, arrange, save, cancel) goes where the page says, its header
  diagramRegistry    the kinds a diagram of the app may draw: the base series, Dataverse, scenes
src/diagram/diagram.css         the colors of a doc page as variables, its shared classes in their layer,
                                and under a diagram alone the reset a doc page has from its base styles
src/diagram/diagram-ui-common.jsx   what those modules import as the page's common ui: the icons
```

The build needs react-doc's checkout (found by the app's configuration: `DMT_REACT_DOC`, then `reactDoc.pathCandidateList` ([where react-doc is](dmt_impl_config.md#where-react-doc-is)); `app/script-build/app-config.js` reads the configuration before any backend runs) and none of its `node_modules`: every library the diagram modules import, including `unist-util-visit` for shared document parsing, is the app's own copy (`resolve.dedupe`). The common-ui alias covers imports from both the package and react-doc's shared components. The stores of the diagrams change their state outside actions, as on a doc page (`configure({ enforceActions: 'never' })`), and read whether the page is dark from a class on the document, which the app sets from the system.

**A generic node in the framework, the structure in the app.** What the framework got for the app is generic and documented there: the icon node `card-icon` with its caption, the outline arranger, a diagram without a canvas, the scenes of one database alone with the tables looked up from outside, an index of a database too large for one diagram, a canvas drawn by hand kept in step with its tables (`migrationCanvasSync`), a source of the editor's create panel and the command placing what it brings (`@react-doc/.../card-diagram-impl.md#icon-nodes`, `@react-doc/.../card-diagram-arrange.md#the-outline-arranger`, `@react-doc/.../power-platform-migration.md#one-database-alone`, `@react-doc/.../card-diagram-impl.md#sources-of-the-create-panel`). Which nodes there are, how they hang together and what a click does is the app's.

## The resource graph

`src/graph/` is the layer over the framework that fills it with data and decides the structure: pure functions from the graph of the resources (`ResourceGraph`, from `project/graph`) to a diagram. A node carries `link`, the path of its resource or `action:{kind}`; what a click does is the page's.

### The side panel

**The tree of every resource of the tool shown, the same whatever is shown**: its landing page (the overview), the kinds (each folded or open by its reader), their resources, what each holds; the one shown is marked where it stands, with dashed lines along the right edge to what it uses and what uses it. Going anywhere moves the mark and those lines, never the tree. Its design, the principles its drawing follows (structural stability first) and what to check when changing it are a document of their own: [dmt_impl_ui_side.md](dmt_impl_ui_side.md).

### The overview

**The landing page is one canvas of every resource, panned and zoomed like any viewport of the framework**, with no title and no form: the diagram is the page. It is one scene with two views (`view/Overview.jsx`, `DiagramPan`), switched by the buttons at its top right, where a magnifier opens the search and another button brings the camera back to where the view started (everything in sight); the zoom buttons stand at its bottom left. The view chosen is remembered.

| view | what it draws | built by |
| --- | --- | --- |
| **by what hangs together** (the first) | the resources joined by a use, in groups (the connected components of the graph): in a group, what is used stands at the left of what uses it (an API system, its database, the pool of it, a schema, its plan, its execution), each as near the height of what it is joined to as the others leave room, so the two ends of a line are close; what a resource holds stands under it (a database its canvases). The resources joined to nothing stand together under a caption, and after them one dashed node per kind that can be made | `overviewLinkedBuild(graph)` |
| **by kind of resource** | blocks by kind in the columns a migration goes through (API systems, connections, pools; databases, the migration schema; plans; executions), the head of a block opening the list of its kind, the first 6 resources of each, the dashed node making one | `overviewDiagramBuild(graph)` |

- A resource opens its page, a dashed node its form: the provider of the scene answers the link itself (`linkOpen`), since nothing of the overview is a scene to enter.
- **Lines never lie on each other.** In the first view a line leaves what is used at its right, runs down or up a lane in the room before the column of its user, and enters the user's mark; a lane belongs to one used thing, so only the lines of one end share it. One of many of a kind (the accounts of a pool, the other connections of a database) joins the group and draws no line: the page of the resource says it. In the second view the lines get their lanes from the arranger of ER diagrams (`er-lanes`) and are drawn between neighbouring columns only, so no line crosses a block.
- **What is drawn is searched** with the framework's search (`@react-doc/.../card-diagram-impl.md#search`): the magnifier, or Ctrl/⌘+F while no dialog is open (the app has no find of a page for the framework to register with, so the page answers the key itself). The bar stands under the buttons of the top right; an icon node is found by its name, the line under it and its badge, never by its icon or tones.
- A line leaves a resource **at the end of its words** (the anchor `text` of the icon node), not at the right edge of its node, whose width is the column's: a short name is not followed by a stretch of nothing before its line. It leaves **at the height of the title**, not between the title and the line under it (`titleOffsetOf`, `titleRiseOf` in `graph/graph-diagram.js`; routes with corners take the same height).
- The same graph gives the same scenes (the `signature` of the provider), so the camera a reader left stays while nothing changed.

## Example resources

**What the example made is marked one way everywhere**: the word EXAMPLE in small capitals in a dashed outline after the name (`ExampleMark` of `components/index.jsx`; in a diagram, the `badge` of an icon node, which looks the same): on the page of the resource, wherever it is named as a link, in the lists, in the side panel and on the overview. Never a word put into the name or into the line under it. A canvas of an example database is an example too. The names the example gives say nothing of a real system ([dmt_impl_example.md](dmt_impl_example.md)). **The config `example.isHidden` hides them**: the side panel and the overview are drawn from `store.graphShown` (the graph without its examples, a collection counting what it shows), the lists from `store.listShown(list)`; the path of an example still opens it.

## The page of a database

**Opening it reads nothing from the database**: it shows what was read, with when, and offers the actions that read ([The object of a database](dmt_impl_schema.md#the-object-of-a-database)).

```text
◉ name ✎   [API system] [side]                                        [Remove]
[ Connections: the default one marked, pools ]  [ In the migration: side, schema, API system, read last; check ]
Tables        [ search ]  count                                  [Read the names again]
              (tag)(tag)(tag) …   display name and logical name; a dot: its columns were read
Option sets   [ search ]  count                                  [Read them again]
              (tag)(tag) …        the global ones, and the local ones of the tables read (a dot)
Main canvas   [ which ▾ ] tables · read when                     [Open the canvas]
              the canvas, looked at
Scans and canvases                                               [New canvas]
              a table: every scan with what it made last (run, run again), the canvases made by hand;
              its kind (a scan into a list, a scan into a canvas, a canvas made by hand), how many it
              holds, when it was read, its versions; make it the main one, remove it
Activity      the scans run, as messages
```

- **Names as tags under a search** (`NameTagSearch`, `components/NameTag.jsx`): the tags wrap into a fixed number of rows and what does not fit is not shown, so many names take little room; typing narrows them and marks the words typed, and the rows follow how many names there are in all, never what is typed, so the page keeps its height. A tag opens the table (its columns, its option sets as cards with their values, when it was read, *Read it again now*, and putting it on a canvas of a person, new or existing) or the option set (its values and labels, the columns using it), each in a dialog. A table never read is read from the database when its tag is opened, and kept nowhere until it is put on a canvas.
- **A scan is a request sent to the database** (`database.scan`): only the requested action runs. Its button's busy key includes both database and action (`scan:{database}:{action}`), so a table-name scan never gives the option-set button a spinner, or vice versa. Other scan controls remain disabled until it finishes, matching the backend's one-scan-per-database rule. Only the matching scan row shows available progress, and its reply stays under *Activity*. Custom-canvas rows keep their saved read time, including while progress has been cleared and the resource refresh is still finishing.
- **The API system is said, not chosen here**: it was chosen when the database was made.

## Canvases

A **canvas** ([Canvases](dmt_impl_schema.md#canvases)) is tables of a database as they were read, looked at together. Its page says how it was made and when it was read, its database, its tables (a list opening one), and offers to read it again (a new version; a dot on the history button when the last reading found changes, and a dialog listing what changed in each reading), to make it the main canvas of its database, to duplicate it as a canvas of one's own, to draw the system columns too, to remove it.

| | a canvas made by a scan | a canvas made by a person |
| --- | --- | --- |
| drawn as | a viewport of scenes with a path system of its own (`CanvasLook`, `migrationDbProviderBuild`): the canvas, a table with what refers to it and what it refers to, a lookup, an option set, a table from outside. A database of more than 40 tables opens on an index of them instead of a diagram | one diagram: **looked at** (panned and zoomed, nothing moves) until **Edit** (or a double click on it) opens it in the visual editor of the framework (`DiagramEdit`); **Save** and **Cancel** end the editing |
| changed by | running its scan again | a double click on empty canvas, while it is edited, opens **the create panel of the editor**, which the app fills (`@react-doc/.../card-diagram-impl.md#sources-of-the-create-panel`). Its first entry is the action **Add tables**: the panel goes into a state, said in a line over its field and left by Escape or its button, where tables are found by words and ticked, then read from the database and placed together (**Add tables…** of the header opens the editor with the panel in that state). Under it stand **the tables of the database found by the words typed** (the names listed last; none listed yet, they are read then; no table by these words, the panel offers to read the names again); the table chosen is read then and placed where the click was, with the option sets its columns use and the lookups to and from what the canvas holds. Cards are dragged; notes, color blocks and lines are added by hand; a card removed takes its table off the canvas when the drawing is saved |
| saved | by the backend, when the scan ends | **Save** of the editor's bar (in the header of the page): a new version, and the canvas is looked at again; **Cancel** leaves the editing with the drawing as it was saved |

Adding one or several tables to a user's canvas first synchronizes its database cards, then applies the existing **er-lanes** arranger to its lookup and choice lines (`src/graph/canvas-diagram.js`). Both nodes and routes enter the draft in one `graphSet` history step: undo/redo includes the routing, and Save keeps it. Cards stay where they were placed, hand-drawn routes remain untouched, and any arranger reports appear in the editor. Opening or refreshing a saved canvas does not automatically rearrange it; existing drawings can be routed explicitly through Arrange.

Every option set is a card of its own in both, local ones too. A table of a canvas says whether a migration schema of the workspace freezes it (`isInSchema`). A migration schema is drawn with the same views: its frozen sides and maps made into the items those views draw (`graph/mig-schema-scenes.js`), so its scenes are seen in the app with no react-doc running.

## Block maps

**Many small things of one kind are drawn as a map of blocks, each block's look saying its state**, read at a glance as a disk scan is: where the work is, what is done, what failed.

```text
src/components/BlockMap.jsx the drawing, knowing nothing of what a block stands for
  <BlockMap stateList sectionList size? onBlockClick? />
    stateList     [{ id, label, tone, look }]   look: outline (not there yet) | soft | fill | stripe (partly)
                                                | pulse (at work now)
    sectionList   [{ id, label?, groupList: [{ id, label, note?, blockList: [{ id, state, title?, fieldList? }] }] }]
  a legend of the states in use with their counts; the groups, each a label and its blocks; what is
  said of a block when the pointer is on it. One listener and one tooltip serve every block; the
  blocks shrink as they become many (14, 11, 8 px)
src/blockmap/block-data.js   what the maps of the app show: the layer reading the answers of the backend
  poolBlockMap            the connections of a pool, as its last test found them: not tested, answers,
                          answers as a user another also is, does not answer
```

A new map is a list of states and a function making sections of blocks; nothing of `BlockMap` changes.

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

## Languages

English, which the code is written in, and Japanese (`i18n.js`, `i18n-ja.js`; a part of the app may keep its Japanese in a file of its own merged there, `i18n-ja-{part}.js`: `core`, `mig-schema`, `mig-run`). **A text is translated where it is drawn, by its English wording**: `t('Read the schema')`, and with what it names `t('{count} tables of {name}', { count, name })`, the places keeping their braces in every language, in any order. A language is a dictionary from the English wording; a text it does not hold is drawn in English, so a new text never breaks a language (`window.dmtTextMissing()` lists the texts drawn so far that the language shown lacks).

- The shared pieces translate the texts they are handed (`components/index.jsx`: the title of a column, the label of a pair, the word of a state, what a button says, a notice), so most of a view needs no call of its own.
- What the backend words (the labels and texts of the resource graph, what a form asks, the titles of messages) goes through the same dictionary, with patterns for the texts carrying a number (`4 connections`, `18 of 18 steps`). The reasons of errors stay as the backend says them.
- A word that means two things in English is told apart by a context: `tc('source', 'text')` is looked up as `text::source` (the text a translation is made from), while `t('source')` is the source of a migration.
- The name a resource gets when none is typed is in the language shown (`接続 5`).
- The language is chosen in the header line and remembered (`localStorage`); until a person chooses one, the app is shown in the language of the config key `language.default` ([dmt_core_config.md](dmt_core_config.md#the-keys)), kept from the last time it was read so the next start draws in it before the backend answers, and in English (the code's own) before any config has been read. The app is drawn anew when it changes. The small window of the start reads the same choice.

A new language: a dictionary like `i18n-ja.js`, named in `LANGUAGE_LIST`, `DICTIONARY` and `PATTERN_LIST` of `i18n.js`.

## The forms

Built-in frontend plugins are registered in `src/plugins/index.jsx`: each supplies actions for a slot of a page (`PluginActionMenu`), dialogs and message-result components; core views only render registered contributions. Shared `ActionMenu` renders the actions of a slot in a dropdown from an icon-only button, placed beside a heading by `Section.titleAction` without changing existing right-aligned actions; the page of a database has a download button beside *Option sets*. Its sole item now, Export as Excel, and its panel are described in [dmt_impl_plugin_option_set_export_excel.md](dmt_impl_plugin_option_set_export_excel.md). Beside *Main canvas* is the download menu of the slot `database` / `canvas`: Export the ER diagram as HTML ([dmt_impl_plugin_er_diagram_html.md](dmt_impl_plugin_er_diagram_html.md)), whose file is drawn by the viewer bundle, a second entry of the renderer (`frontend/viewer/`).

**A dialog keeps its size while it is open**: what is done inside it (a row chosen, a field shown or hidden, a text loaded) never makes it jump (`FormDialog` of `components/index.jsx`).

- It stands at a fixed distance from the top of the window, not in its middle: when it grows, it grows downward, and what the reader looks at stays where it is.
- A detail dialog (`DetailDialog`: tables, option sets, versions, changes, the remembered layout) has one height whatever it shows: its content scrolls inside, and a part with `flex: 1` takes the room left (the text of a version).
- A form grows when something is added to it and never shrinks while it is open: a field that goes, or a line that empties, leaves its room.
- Its width is that of its size (`width`), whatever it holds.
- Inside, a line whose words depend on what is chosen keeps one height in every state, and is never left empty (*Choose a version…*, *This version can be made…*); a field that comes with a choice stands beside it in the same row rather than under it (the name of a new group beside the choice of the group).

Every form is a dialog over the page (`view/Dialog.jsx`, `FormDialog`), opened with `store.dialogOpen(name, param)` from a button of a page, the **+** of the header or a dashed node of the overview: another folder worked in, the example; a connection made, signed in, its place, its secrets, its options; a database made (with its API system, chosen once), bound, removed; a canvas made, removed; a resource renamed (one form for every kind, opened by the pencil beside its name: `Rename`, [Renaming](dmt_impl_project.md#renaming)); a table or an option set of a database looked at; several tables added to a canvas; the changes of a canvas; a data item of a database with its versions; a plan derived; an execution made; the migration schema made, tables written into it, items copied into it. A form does its action, reads everything again, closes, and goes to what it made. **No form asks for an id** (the tool gives it), and a name is never mandatory: the field shows in grey the name the resource gets when it is left empty. A form shows only what means something for what is being made: a connection's fields follow its authentication (`connection/method/list`), with what is seldom needed behind *More options*. A new connection of a Microsoft account takes user and password at once and connects with them; with no password it goes on to the sign-in; and where the account sees several environments and none was named, to a list of them to choose from. The environment is typed in whatever form a person has it, and the form says back what it took it for (`environment.js`): an environment id, the address of a portal page holding one (the id alone is kept, and shown set apart), the url of a database (kept as `https://{host}`), nothing; a text that is none of these is said not to be recognised, and the form does not go on. A page holding more of a resource than the lists reads it again when everything is read again (`store.refreshCount`).

## The store

The shape the app was left in (pane sizes, what is folded, column widths, modes) is a store of its own, `uiState` (`src/ui-state.js`), read before the first page is shown and written as it changes ([Remembered state](dmt_impl_config.md#remembered-state)); a view reads `uiState.get(key)` and writes `uiState.set(key, value)` instead of the storage of the browser.

`AppStore` (mobx): `workspace` (the folder the resources lie in), `isSideShown`, `graph` (replaced whole on every read: one graph with a root per tool), the lists (`apiList`, `databaseList` each with its canvases, `connectionList`, `planList`, `executionList`, `schema`, `docServer`, `sqlQueryList`, `sqlGroupList`), `path` with `historyList` and `forwardList`, the tool shown and its landing page (`tool`, `root`, derived from the path; `toolPathLast`: where each tool was left), `dialog`, `busy` (the actions in progress, by key), `notice` (shown as a snackbar: a success goes by itself, an error stays until closed). **The backend is the truth**: after a write everything is read again (`refresh`), never patched. A view of something running reads it every second while it runs. Which folder the app works in is the backend's to say (`home/workspace`), so the app keeps nothing of its own about it.

## Look

**Every view is made of Material UI components and of diagrams**, with no stylesheet of its own beside what the diagrams need: layout by `Box`, `Stack` and `sx`. The theme (`src/theme.js`) gives the components the look of react-doc: the neutral colors of fumadocs (light and dark, following the system), its Geist font, dense controls (small buttons, fields, chips, tables), thin outlines instead of shadows (`Card` and `Paper` outlined), cards padded tightly (10 over, 16 beside, 14 under), so a card whose first line holds a button does not start with a gap. A resource has one face wherever it is named: the round mark of its kind, in a diagram (`card-icon`) and outside one (`ResourceIcon`: a title, a menu, a card). **A field and a button have one height** (`CONTROL_HEIGHT`, 32, in the theme), so they stand on one line wherever they meet: a folder field with its **Choose…**, a search beside buttons. A field in a row of buttons has no floating label (`SelectField isCompact`). Paths are never in a monospace font; a page keeps its height when something is chosen. **A time is always shown with the zone it was written in** (`timeShort`: `2026-11-10 23:38:30 +09`), read from the text itself, so it says the same on every machine.

### The icon

One folder per build target and per version in `main/app/icon/` (`icon/{target}/{YYYYMMDD}`, the version named by its date, as electron-template keeps its own): `icon.svg` as drawn (a square viewBox, no font), and what `icon_derive.py` derives from it (`icon-1024.png`, `icon.ico`, `icon.icns`, `splash.bmp`). A target names the version it uses in `app-target.yaml`, and nothing else does: the build gives the executable its icon, and the pages are handed the svg of every target and show their own (the cover of the start, the header line). `icon/README.md` says how to add one; what each draws is in [The icons](dmt_impl_build.md#the-icons).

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

## Trees

**Where things stand in folders a person makes, they are drawn as a file manager draws them** (`components/TreeView.jsx`, general purpose: it knows nothing of what its things are). It follows what `TreeView` and `ItemTree` of react-comp-misc do (`2025/react-comp-misc/src/layout/tree/`, `src/app/side-list/`), made for this app and of Material UI. The queries kept of a conversion are such a tree in the side panel ([s2f_impl_ui.md](s2f_impl_ui.md#the-tree-of-a-conversion)); the files of a C# program are another, read only.

```jsx
<TreeView itemList selectedId onOpen onFolderOpen?
          foldedIdList onFoldedChange
          title? action? isSearchable? searchPlaceholder? empty?
          iconOf? textOf? titleOf? menuOf?
          onRename? canRename? onMove? canDrag? canDrop?
          isHeadFolder? isHeadFolded? onHeadFoldedChange? isHeadArrowShown? />
```

**The tree draws and says what the reader did; what it means is the caller's**, given as functions, so the same tree serves a place where things are only looked at and one where they are renamed and moved:

| | the tree | the caller |
| --- | --- | --- |
| what there is | `itemList: [{ id, parentId, name, isFolder? }]`, in the order things stand in their folder; the one shown elsewhere (`selectedId`) is marked | what a thing is, its mark (`iconOf`), a few words at the end of its row (`textOf`), a word or two right after its name in the place of those (`noteOf`: how it is joined to what is shown elsewhere, where a line drawn to the row ends) |
| opening | a click or Enter on what is no folder (`onOpen`); a folder folds and opens by its arrow, and with `onFolderOpen` its name opens it as a file's does | where that leads; which folders are folded (`foldedIdList`, `onFoldedChange`: it may remember them) |
| searching (`isSearchable`) | a field opened from the head line (its button, Ctrl/⌘+F, or `/` in the tree): what matches is lit in the names, what does not is left out, the folders of a match stand open whatever was folded, a folder that matches keeps what it holds; the count of matches beside the field; down goes into what was found, Enter opens the first match, Escape ends the search | nothing |
| renaming (`onRename`) | a name changed in its place: F2, or *Rename* of the menu; Enter or leaving the field says it, Escape gives it up | `onRename(item, name)`: what renaming is; `canRename(item)` |
| moving (`onMove`) | a thing dragged by its row (after a few pixels, so a click stays a click): a line shows where it would stand, over or under a row, or the folder it would go into is lit; a folded folder the pointer rests on opens; the tree scrolls near its edges; Escape gives it up; nothing is said when it is dropped where it stands | `onMove(item, { parentId, beforeId, afterId })`: right before one, right after one, or the last of a folder (neither); `canDrag(item)`, `canDrop(item, { parentId, target, position })`. **How the order is kept is the caller's**: the queries keep a rank each ([s2f_impl_query.md](s2f_impl_query.md#the-tree-of-a-conversion)) |
| what can be done | a `⋯` button on a row under the pointer and the right button of the mouse open `menuOf(item)`; *Rename* is its first line when the tree renames. A line of the menu is done once the menu is gone, so a field it opens keeps the keyboard | the lines, each with what it does |

The keyboard: the arrows move from row to row, right opens a folder and left folds it (or goes to its folder), Enter opens, F2 renames, Home and End go to the ends. Nothing is dragged while a search is on: the rows shown are not the order of the tree. What the tree draws from its things (`treeRowListBuild`, `matchRangeList`) is in `components/tree-data.js`, which draws nothing and is tested without a browser (`frontend/tests/tree.test.mjs`).

**A tree may be one folder of something larger** (`isHeadFolder`): its head line is then a folder holding the whole tree, its title read as a name (*Queries*), and a click on it folds and opens the tree, which the caller keeps (`isHeadFolded`, `onHeadFoldedChange`); what it holds stands one step in, and folded, the head is marked when the one shown is inside. Without its arrow (`isHeadArrowShown={false}`) the fold is drawn by what holds the tree, an `IconTree` on its fork; `treeHeadMarkOf` says where the mark of the head is, for the line drawn to it.

## Icon trees

**Things in a hierarchy that a reader finds by their marks are drawn as marks joined by lines** (`components/IconTree.jsx`, general purpose; its layout, without React, `components/icon-tree-data.js`, tested in `frontend/tests/tree.test.mjs`). It is a still diagram of the card diagram framework: a node per item, drawn as the caller says (`nodeOf`, an icon node for the side panel), a level one step right of its parent, a line down from the parent and into each child. The side panel is one ([dmt_impl_ui_side.md](dmt_impl_ui_side.md)).

```jsx
<IconTree itemList nodeOf width foldedIdList onFoldedChange focusId?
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

**The views are made of a small set of common pieces, and the pieces are made of Material UI.** Material UI stays the base: it has every control the app needs, one theme gives all of them the look of react-doc, and nothing else would have to be learned or styled twice. Shared base components live together in `src/components/`: `index.jsx` includes `DataTable`, dialog frames and page controls; `FormFields.jsx`, `NameTag.jsx` and `BlockMap.jsx` hold the other reusable controls. Domain views and diagram-framework adapters stay in their own folders. A view does not reach for Material UI where a piece exists: shared behaviour and translations are decided once.

| Piece | What it is |
| --- | --- |
| `Page` | a page: the mark of its resource, title, badges, a sentence, its actions; with the `path` of its resource, the button renaming it (`RenameButton`) |
| `Section` | a part of a page under a heading, with a sentence and actions |
| `PartCard` | a card saying one thing of a resource: a title, what can be done with it at the right, what it holds |
| `CardColumns` | responsive independent card columns with uniform 12px gaps; distributes cards by row index, without sharing row heights. Used on connection, API, pool, database and schema card groups, including API/pool lists. Narrow layouts restore the original single-column order |
| `DataTable` | rows in columns (`columnList: [{ key, title, render?, isNum?, isNoWrap? }]`), rows clickable and chosen; a number, a header and a column said `isNoWrap` (a time, a word) are never broken. **Its columns are resized by dragging the border between two headers**, as the folder view of react-comp-misc does (`2025/react-comp-misc/src/layout/folder/`, `comp_folder.md#column-width-resize-behavior`): only the dragged border moves, the columns on both sides of it keep their widths and the last column, which fills the table, gives or takes the difference, so the table never grows past its box (a table whose columns need more than its box already, and scrolls sideways, has nothing to fill: there the dragged column alone changes, never wider than the box); while dragging only a line shows where the border will be, stopping at the least width of a column and following the mouse again when it comes back, and the widths change on release; the border is taken a few pixels on either side of it, and a press that moves nowhere changes nothing. The widths are kept per table (`tableId`), and a double click on a border gives them back to the table |
| `ReorderTable` | <a id="reorderable-tables"></a>a `DataTable` whose rows a person puts in order (`components/ReorderTable.jsx`; `onReorder(nextRowList)`, `labelOf(row)`, `disabled`). Each row gets a drag handle beside up/down buttons. While dragging, the row dims and a line shows where it will land; it lands on release, Escape cancels without closing a dialog around it. Near the top or bottom 48px of the nearest scrolling area (or the window), that area scrolls by itself: faster the closer the pointer is to (or past) the edge, accelerating up to 3× while held there, in whole pixels so slow scrolling never stalls. The handle also moves its row with the arrow keys. `listMove` and `edgeScrollSpeed` are exported for reuse and tests |
| `ResourceLink`, `ResourceLinkList` | a resource named anywhere (a cell, a card, a sentence): its mark and its name, opening it. By its path, so every kind is drawn and opened the same way |
| `ResourceIcon` | the mark of a kind of resource, with a dot for its state |
| `ExampleMark`, `NameCell` | the mark of an example resource, and a name with it for a cell of a list ([Example resources](#example-resources)) |
| `StatusChip` | a state in a word and a color |
| `KeyValue` | pairs: a label, a value |
| `ActionButton` | a button with an icon, busy while its action runs (`busyKey`); `isCompact` is 24px high for in-table actions such as Bind, without changing normal 32px toolbar controls |
| `SelectField` | a choice of one from a list; with a word for nothing chosen; compact in a row of buttons |
| `FormDialog`, `NameField`, `CheckList`, `FolderField` | a form over the page and reusable fields (`components/`); create/edit forms keep their footer confirmation and cancellation |
| `DetailDialog` | tables, option sets, data-item versions and canvas-change popups share a top-right header for close, refresh and applicable actions; no footer controls. The header stays outside the scrolling content, wraps on narrow screens, and retains Escape/backdrop dismissal |
| `Empty`, `TwoLine`, `Bar` | a place with nothing yet; a value and a word on it; progress |
| `BlockMap` | many things of one kind as blocks in their states ([Block maps](#block-maps)) |
| `PanelSplit` | two panes with the edge between them dragged ([Resizable panes](#resizable-panes)) |
| `TreeView` | folders and what they hold, as a file manager draws them, searched, renamed in place and put in order by dragging ([Trees](#trees)) |
| `IconTree` | marks joined by lines, a level one step right of its parent, folds on the forks; an item may be a slot another tree fills ([Icon trees](#icon-trees)) |
| `LogList` | lines a reader picks as files are picked, and copies ([Lists picked and copied](#lists-picked-and-copied)) |
| `TagList` | the tags of a thing as small badges, drawn from a registry by their ids ([Tags](#tags)) |
| `CodeEditor` | a text of code written or read, its words colored by what they are (SQL, XML), in the colors of the theme, light and dark: `value` and `onChange` like a field; `problemList` underlined where each stands; `selection` to go to a place; `onSave` for Ctrl/⌘+S. It is CodeMirror 6 (`components/CodeEditor.jsx`) |
| `MessageThread`, `MessageContent` | what was asked and what came of it ([The messages](#the-messages)) |
| `NameTagSearch`, `Highlight` | many names as tags under a search, in a fixed number of rows; optional generic badge and filter slots. The search, a compact filter (as wide as its words), the count and the actions share one row, wrapping only when narrow. Option sets show explicit global/local badges and a type selector ([The page of a database](#the-page-of-a-database)) |
| `DiagramStill`, `DiagramScenes`, `DiagramView`, `DiagramEdit` | a diagram of the card diagram framework ([The diagrams](#the-diagrams)) |

A text handed to a piece is drawn in the language of the app ([Languages](#languages)). Material UI is used directly for layout (`Box`, `Stack`), for words (`Typography`), and for a control no piece wraps yet; a control used a second time in the same way becomes a piece.

## Packaging and delivering

How the app is built into its executables (the build targets, the packages, the command), what a build holds, and how a build is sent to the test machine are a document of their own: [dmt_impl_build.md](dmt_impl_build.md).
