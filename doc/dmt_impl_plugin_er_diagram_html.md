<!-- The ER diagram of a database as one HTML file: a built-in plugin, its workflow, its rules, the viewer it is drawn by. Parent documents: dmt_impl_api.md (plugins), dmt_impl_ui.md (plugins of the app); the option-set Excel export (dmt_impl_plugin_option_set_export_excel.md) is its sibling -->

# The ER Diagram as HTML: Design

**The export turns one saved version of a canvas made by a scan into one HTML file** a person opens anywhere, with no app, no backend and no network: the ER diagram of the tables the scan read, each table and each option set a card, a click on one going into its scene, the lookups between tables scenes too, the path bar above. It is the same set of scenes the app draws of that canvas (`CanvasLook`, cloud-dev-vis `migrationDbProviderBuild`), written into a page with what it was made of. It is a built-in plugin: `backend/dmt/plugins/er_diagram_html.py` and `app/frontend/src/plugins/er-diagram-html.jsx`, beside the option-set Excel export.

```text
the page of a database (its details)
  Scans and canvases ⤓                  the download menu beside the heading (PluginActionMenu, slot database / canvas)
     └ Export the ER diagram as HTML     the panel: canvas, its version, option sets, file name
          │ store.messageSend('database.er.export', '/database/{id}', param)
          ▼
  export_run                            one version of the canvas + at most one of the option-set list →
                                        the items the views draw → the viewer + the items, one file
          ▼
  {project}/export/er-diagram/{exportId}.html   (+ {exportId}.json: its file name and its source)
          ▼
  the reply in Activity                 counts, the source (object, item, version, read time), Download HTML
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
| `er-diagram-html/input { id }` | `database`, `canvasList` (the canvases made by a scan, those holding tables first, the newest first: `id`, `name`, `action`, `time`, `tableCount`, `versionList`), `choiceVersionList` (as the Excel export lists them), `canvasDefault`, `choiceDefault` |
| `er-diagram-html/export { id, canvas?, canvasVersion?, isChoiceList?, choiceItemKey?, choiceVersion?, fileName?, language?, tableScope? }` | `exportId`, `fileName`, `tableCount`, `choiceCount`, `choiceAsideCount`, `source` |
| `er-diagram-html/download { exportId }` | `fileName`, `mimeType`, `base64`, `source` of a file exported before |
| action `database.er.export` | the same parameters, sent to `/database/{id}`; its reply is the component `er-diagram-html` with the result, never the file ([dmt_impl_message.md](dmt_impl_message.md)) |

The exports stay in `{project}/export/er-diagram/` until removed by hand, so a reply in Activity downloads its file again any time.

## Changing it

- What is drawn is decided by the items: change `items_build`, not the viewer, so the app and the file draw the same; keep `canvas_view` and `items_build` making items alike.
- A word of the page is in `WORD` of `ViewerPage.jsx`, in both languages.
- Run `tests.test_er_diagram_html` (the viewer is a stub there, `DMT_VIEWER_DIR`); then build the viewer, export from a project of example data, and open the file from `file://` with Playwright: a table and an option set clicked into, the menu of the path bar, light and dark, no error in the console.
