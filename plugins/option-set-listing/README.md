<!-- The plugin Option set listing: the Excel workbook it writes of an option set scan result (a special export of an item a database or another plugin holds, or of one loaded here from a file or copied here), narrowed by an option set scope; it makes no item of its own. The framework it is a plugin of: ../../doc/dmt_core_resource.md. The workbook and its rules: ../../doc/dmt_impl_plugin_option_set_export_excel.md -->

# Option set listing

**The option sets a scan read of a database, listed for a person to read, filter and hand on**: each option set a row, with its display name, its logical name, whether it is global or local, its values with their labels, and the table columns using it ([The workbook](../../doc/dmt_impl_plugin_option_set_export_excel.md)).

```text
an option set scan result ── held by a database or another plugin of the workspace (used where it is), or loaded here from a file or copied here
an option set scope (optional) ── the option sets listed
        │
        └── as an Excel workbook: a special export of the scan result, for people, never loaded again
```

**It makes no item of its own.** A special export is an export of an item something holds ([A file, a special export](../../doc/dmt_core_resource.md#a-file-a-special-export)): here the scan result a database holds, or one loaded into the plugin from a file (held, saying its file, removed whenever asked). What it writes is recorded (the scan result, the parameters, when), never kept.

| | |
| --- | --- |
| declared | `plugin.yaml` (`dmt.kind/1`) |
| its code | `python/option_set_listing.py` (the plugin: its export), `python/option_set_workbook.py` (the workbook: [dmt_impl_plugin_option_set_export_excel.md](../../doc/dmt_impl_plugin_option_set_export_excel.md)) |
| its data | `{workspace}/plugin/option-set-listing/`: the scan results loaded or copied, the records of its exports |
| in the app | `app/frontend/src/plugins/option-set-listing/`: its page, its form, its entry in the menu beside the option sets of a database |

| special export | of | told | writes |
| --- | --- | --- | --- |
| `workbook` *Excel workbook* | an option set scan result (`dmt.option-set-scan/1`) | `scope`: an option set scope (`dmt.option-set-scope/1`), optional; parameters `language`, `columns`, `kinds`, `excludeBoolean`, `groupList`, `fileName` | `.xlsx` |

**What a scan result does not hold is refused, never written empty**: local sets asked of a scan of the global ones alone, the columns using a set asked of a scan that did not read them. To list something newer, scan first, on the page of the database.

Tests: `backend/tests/test_plugin_option_set_listing.py`.
