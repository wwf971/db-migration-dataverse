<!-- The ER diagram of a database as one HTML file: a built-in plugin, its workflow, its rules, the viewer it is drawn by. Parent documents: dmt_impl_api.md (plugins), dmt_impl_ui.md (plugins of the app); the option-set Excel export (dmt_impl_plugin_option_set_export_excel.md) is its sibling -->

# The ER Diagram as HTML: Design

> **Since 2026-12-15 this is the plugin *ER diagram visualization*** (`plugins/er-diagram-visualization/`, [dmt_core_resource.md](dmt_core_resource.md)): **a diagram is drawn by its action `draw`** from a table scan result (found by type: one a database holds, at its head or a version, or one loaded from a file), with an option set scan result or none and a table scope, **and held by the plugin**; **the HTML page is its special export `page`**, written of a diagram it holds. The form of the app does both at once. **The page is never kept**: it is written where the person says, and a record of it stays with the plugin. There is no `er-diagram-html/*` api, no request `database.er.export` and no file in `{project}/export/` any more. What is drawn, the page and the viewer are as this document says; where it says *a canvas made by a scan*, read *a table scan result*.

**The export turns one saved version of a canvas made by a scan into one HTML file** a person opens anywhere, with no app, no backend and no network: the ER diagram of the tables the scan read, each table and each option set a card, a click on one going into its scene, the lookups between tables scenes too, the path bar above. It is the same set of scenes the app draws of that canvas (`CanvasLook`, cloud-dev-vis `migrationDbProviderBuild`), written into a page with what it was made of. It is the plugin *ER diagram visualization*: `plugins/er-diagram-visualization/` (its code in `python/`) and `app/frontend/src/plugins/er-diagram-visualization/` (its form and its page).

```text
the page of a database               Download the ER diagram ▸ Export the ER diagram as HTML (a menu place of its scans)
the page of the plugin               Export the ER diagram as HTML…
     └ the form                      a table scan result (a version of it), an option set scan result or none, a table
          │                            scope, the file name (a browser); Load from a file… beside each
          │ action/run { resource: er-diagram-visualization, action: draw, input: { scan, optionSets?, scope? } }
          ▼
  action_draw                        the scan result handed over → the items of the diagram → a diagram held
          │                            (dmt.diagram-data/1), its execution naming what it took
          │ export/run { resource: er-diagram-visualization, export: page, item: the diagram, param: { language }, to? }
          ▼
  export_page                        the diagram + the viewer bundle → one HTML file: written where the person
                                     says, or downloaded; a record of it kept, never the file
```

## Principles

**1. One export, one version of one canvas, and at most one version of the option-set list.** The canvas is one made by a scan (origin `action`: what the database was when it was read, with every table it read); a canvas made by a person is a drawing, not a reading, and is not offered. A table looked up from the canvas and not on it is named by what the canvas holds, never by another reading (not even the list of table names). The option sets come from the canvas, or from one version of the list a person chose.

**2. Looking costs nothing.** The panel and the export read saved versions only; nothing connects to the database. To export something newer, scan first, from the page of the database.

**3. The exact source is said three times.** In the reply (`source`), in the page (a `<meta name="dmt-source">` and the line over the diagram) and in the sidecar `{exportId}.json`: the frontend object (`object`, `objectName`), the database, the data item of the canvas (`key`, `itemId`, `versionId`, `time` read, the `action` of the scan) and of the option-set list (`key`, `itemId`, `versionId`, `time` read, `scan` parameters), or none.

**4. A plugin, not a feature of the core.** Its apis, action, panel and reply are registered by the plugin; it reads the database's object through `DatabaseObject` only (`canvas_summary_list`, `item_version_list`, `item_data_of`, `item_detail`), with the keys of a database (`canvas.{id}`, `choice-list`).

## What can be chosen

| choice | values | default |
| --- | --- | --- |
| canvas (`canvas`) | a canvas of the database made by a scan | the newest made by a scan of tables (the scan of option sets alone holds none) |
| its version (`canvasVersion`) | a saved version of that canvas | its head |
| option sets (`isChoiceList`, `choiceItemKey`, `choiceVersion`) | none (the sets the canvas holds), or a saved version of `choice-list` (or of the earlier `option-set-list`) | the head of `choice-list` when there is one, else none |
| the tables drawn (`tableScope`) | none (every table of the canvas), or a table scope of the database, the whole of it or some of its groups: its tables are drawn with the option sets they use, the tables they look up outside it as outside cards, no global set beside them; the title of the page and the source say the scope ([Narrowing a view](dmt_core_scope.md#narrowing-a-view)). A scope keeping nothing of the canvas is refused | the panel: the scope the canvas is looked at through; the api: none |
| file name (`fileName`) | a Windows file name, by the rules of every export ([dmt_impl_export_file.md](dmt_impl_export_file.md#the-export-file)); `.html` added when missing | the panel: `er-{database}-{yyyymmdd-hhmm}`; the api: `er-{database}-{exportId}.html` |
| language (`language`) | `en`, `ja`: the few words of the page around the diagram | the language of the app |

The panel lists the versions as `time · version`, the head marked; the option-set versions as the Excel panel does, `time · version · parameters`. Its helper texts do not change with the choice, so the panel keeps its height.

## What is drawn

The items are made as `canvas_view` makes those of a canvas (`table_item_build`, `choice_item_build`), from the version chosen: every table with its columns (the system columns left out unless the canvas shows them), its lookups, every option set a column uses (global and local, state and status), and for a canvas of *Scan: every table* every option set it read. With a version of the option-set list:

- **a set of the list takes the place of the set of the same name** the canvas holds (its labels as the list read them);
- a set a column uses that the canvas lacks is taken from the list;
- **a global set of the list that no column of the canvas uses is not a card of the diagram**: a list of a real database holds hundreds, which would outnumber the tables. Each is a scene of its own, listed in the menu of the path bar beside the tables (`choiceAsideList` of the data; the viewer joins a second provider over them alone), and the line over the diagram says how many there are.

## The page

```text
<meta name="dmt-source" content="database=…; object=…; item=canvas.…; version=…; read=…; choiceItem=…; choiceVersion=…; choiceRead=…">
<style>    the viewer's stylesheet (the font inlined)
<div id="dmt-viewer-root">
<script type="application/json" id="dmt-diagram-data">   { kind: database-er, format: dmt.diagram-data/1, exportId,
                                                          timeExported, language, database, db, canvas, itemList,
                                                          choiceAsideList, source }
<script>   the viewer bundle
```

The json has `<`, `>` and `&` escaped, and the bundle's `</script` written `<\/script`, so nothing in them ends an element. The page fills the window and follows the light or dark of the system, as the app does.

### The viewer

A second entry of the app's renderer, `app/frontend/viewer/` (`main.jsx`, `ViewerPage.jsx`, `database-er.js`, `viewer.css`), built by `app/frontend/vite.viewer.config.mjs` into **one script and one stylesheet**, `app/frontend/dist/viewer/diagram-viewer.js` and `.css`: an IIFE, every dynamic import inlined, the font inlined, the same sources and aliases as the renderer (`@react-doc`, the UICommon shim, one copy of each library), the diagrams through `src/diagram/DiagramHost.jsx`. It draws a data whose `kind` it knows (`VIEW_BY_KIND`: `database-er` now), so another diagram (a plan, a schema) is another kind with its own provider, not another viewer.

| | |
| --- | --- |
| built | `npm run build:viewer` in `app/`; `npm run build:frontend` and `script-build/run-build.js` build it after the renderer, whose build empties `dist/` |
| packaged | it lies in `frontend/dist/viewer/`, which every package carries (`extraResources` → `resources/frontend/viewer/`) |
| found by the backend | `DMT_VIEWER_DIR` (the app passes the folder beside its renderer: `electron/main.js`), else `{repository}/app/frontend/dist/viewer`; missing, the export fails saying how to build it |

A change of the diagrams of cloud-dev-vis reaches exported files only after the viewer is built again; a file already exported keeps the viewer it was made with.

## Apis and the action

| | |
| --- | --- |
| `item/find { type: dmt.table-scan/1 }`, `{ type: dmt.option-set-scan/1 }` | what a diagram can be drawn from: the scan results of every database of the workspace and those loaded, each with its versions (`versionList`; of the option sets, with what each was scanned with) |
| `action/run { resource: { kind: er-diagram-visualization, id: er-diagram-visualization }, action: draw, input: { scan, optionSets?, scope? }, param: { name?, groupList? } }` | the diagram drawn and held: its execution, naming what it took (a reference may name a `version`) and the diagram it gave; `summary`: `tableCount`, `choiceCount`, `choiceAsideCount` |
| `export/run { resource, export: page, item: {the diagram}, param: { language?, fileName? }, to? }` | the page written: `fileName`, `mediaType`, `size`, `summary`, `record`; with `to`, written there; without it, answered as `base64` |
| `item/load { resource, file }` | a scan result, or a diagram, loaded from a file: held by the plugin, removed whenever asked |

Declared in `plugins/er-diagram-visualization/plugin.yaml`; the one api: [dmt_core_resource.md](dmt_core_resource.md#one-api). Its code: `python/er_diagram_visualization.py` (the action, the export), `python/er_diagram_build.py` (`items_build`, `html_build`, `viewer_read`); in the app: `app/frontend/src/plugins/er-diagram-visualization/` (the form, the page of the plugin).

## Changing it

- What is drawn is decided by the items: change `items_build`, not the viewer, so the app and the file draw the same; keep `canvas_view` and `items_build` making items alike.
- A word of the page is in `WORD` of `ViewerPage.jsx`, in both languages.
- Run `tests.test_plugin_er_diagram` (the viewer is a stub in `TestErDiagramPage`, `DMT_VIEWER_DIR`); then build the viewer, export from a project of example data, and open the file from `file://` with Playwright: a table and an option set clicked into, the menu of the path bar, light and dark, no error in the console.
