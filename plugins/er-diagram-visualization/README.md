<!-- The plugin ER diagram visualization: what it takes (a table scan result held by a database or another plugin, or loaded here from a file or copied here, an option set scan result, a table scope), the ER diagram it gives and holds, the HTML page it writes of one (a special export), where its code is. The framework it is a plugin of: ../../doc/dmt_core_resource.md. What is drawn, and the page: ../../doc/dmt_impl_plugin_er_diagram_html.md -->

# ER diagram visualization

**The tables a scan read of a database, their lookups and the option sets they use, drawn as scenes a person walks through**: each table and each option set a card, a click going into its scene, the lookups between tables scenes too ([What is drawn](../../doc/dmt_impl_plugin_er_diagram_html.md#what-is-drawn)). This plugin draws that diagram from a table scan result, and keeps what it drew.

```text
a table scan result ── held by a database or another plugin of the workspace (used where it is), or loaded here from a file or copied here
an option set scan result (optional) ── its sets take the place of those of the same name the scan read
a table scope (optional) ── the tables drawn, with the option sets they use
        │  Draw the ER diagram
        ▼
an ER diagram ── held here: the items its scenes are drawn from, and what it was drawn from
        │        it says the execution that made it; the execution names what it took
        ├── as a file: loaded again as the same diagram
        └── as an HTML page: a special export: one file, read with no app, never loaded again
```

| | |
| --- | --- |
| declared | `plugin.yaml` (`dmt.kind/1`: [A kind](../../doc/dmt_core_resource.md#a-kind)) |
| its type | `type/diagram-data.1.yaml`: `dmt.diagram-data/1` |
| its code | `python/er_diagram_visualization.py` (the plugin: its action, its export), `python/er_diagram_build.py` (the items of a diagram, its page); the page is drawn by the viewer of the app (`app/frontend/viewer/`, built into `app/frontend/dist/viewer/`, or the folder `DMT_VIEWER_DIR` names) |
| its data | `{workspace}/plugin/er-diagram-visualization/`: its diagrams, the scan results loaded or copied, its executions, the records of its exports |
| in the app | `app/frontend/src/plugins/er-diagram-visualization/`: its page, its form (a diagram drawn and its page written at once), its entry in the menu beside the scans of a database |

| action | takes | gives |
| --- | --- | --- |
| `draw` *Draw the ER diagram* | `scan`: a table scan result (`dmt.table-scan/1`); `optionSets`: an option set scan result (`dmt.option-set-scan/1`), optional; `scope`: a table scope (`dmt.table-scope/1`), optional; parameters `name`, `groupList` | `diagram`: an ER diagram (`dmt.diagram-data/1`), held |

| special export | of | writes |
| --- | --- | --- |
| `page` *HTML page* | an ER diagram | `.html`: the viewer and the diagram in one file, the words around it in `en` or `ja` |

**Only a scan result is drawn**: what the database was when it was read, with every table the scan read. A canvas a person drew is no scan result (`dmt.table-scan/1` is a canvas made by a scan of tables), so it is never offered. Nothing connects to a database.

Tests: `backend/tests/test_plugin_er_diagram.py`.
