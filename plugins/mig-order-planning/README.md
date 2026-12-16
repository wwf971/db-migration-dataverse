<!-- The plugin Migration order planning: what it takes (a table scan result held by a database or another plugin, or loaded here from a file or copied here, a table scope), the migration order it gives and holds, the Excel workbook it writes of one (a special export), where its code is. The framework it is a plugin of: ../../doc/dmt_core_resource.md. What an order is and how it is computed: ../../doc/dmt_core_database.md#the-migration-order-of-tables. Its workbook: ../../doc/dmt_impl_plugin_mig_table_order_excel.md -->

# Migration order planning

**In which order the tables of a database can be migrated is told from what was read of them**: a row holding a lookup can only be written once the row it refers to exists, so a table comes after every table its columns look up ([The migration order of tables](../../doc/dmt_core_database.md#the-migration-order-of-tables)). This plugin plans that order from a table scan result, and keeps what it planned.

```text
table scan results ─── held by a database or another plugin of the workspace (at their head, or a version: used where they are), or loaded here from a file or copied here
a table scope (optional) ── of a database: the tables of concern, the whole of it or some of its groups
        │  Plan the order
        ▼
a migration order ── held here: levels, cycles, the lookups deferred, the tables looked up from outside
        │            it says the execution that made it; the execution names the scan result and the scope it took
        ├── as a file: loaded again as the same order
        └── as an Excel workbook: a special export, for people, never loaded again
```

| | |
| --- | --- |
| declared | `plugin.yaml` (`dmt.kind/1`: [A kind](../../doc/dmt_core_resource.md#a-kind)) |
| its type | `type/table-order.1.yaml`: `dmt.table-order/1` |
| its code | `python/mig_order_planning.py` (the plugin: its action, its export, what its records say, an order of before brought to now), `python/mig_order_compute.py` (the order itself: `table_order_compute`, a function of table definitions), `python/mig_order_workbook.py` (the workbook: [dmt_impl_plugin_mig_table_order_excel.md](../../doc/dmt_impl_plugin_mig_table_order_excel.md)) |
| its data | `{workspace}/plugin/mig-order-planning/`: its orders, the scan results loaded or copied, its executions, the records of its exports |
| in the app | `app/frontend/src/plugins/mig-order-planning/`: its page (every order, what was done, the exports written), the page of an order, its forms, its section on the page of a database; the drawing of an order: `app/frontend/src/graph/mig-table-order-scenes.js` |

| action | takes | gives |
| --- | --- | --- |
| `plan` *Plan the order* | `scan`: table scan results (`dmt.table-scan/1`), one or several (**several are joined: a table more than one read is taken as it was read last**, which of the scan results of one database is its active reading); `scope`: a table scope (`dmt.table-scope/1`), optional; parameters `name`, `groupList` (the groups of the scope alone) | `order`: a migration order (`dmt.table-order/1`), held |

| special export | of | writes |
| --- | --- | --- |
| `workbook` *Excel workbook* | a migration order | `.xlsx`: the order level by level, its cycles, the tables looked up from outside, its views drawn (`pictureList`: as the app drew them), in `en` or `ja` |

**An order says what it was planned from** (`source`: each scan result with who held it; of one loaded from a file, who held it when the file was written), and its record says the same in a few figures, so a list of orders reads no data. **The migration orders a file of a database carried before they were this plugin's** (`beforeList` of `plugin.yaml`: the part `.table-order.*`) are loaded here as orders when the file is imported, each saying the file.

**A scope that keeps nothing of the scan result plans nothing**, and says why. A lookup to a table the scope leaves out is not dropped: the table is listed as looked up from outside, named as the scan read it.

Asked through the one api ([One api](../../doc/dmt_core_resource.md#one-api)): `item/find { type: dmt.table-scan/1 }`, `action/run { resource: { kind: mig-order-planning, id: mig-order-planning }, action: plan, input: { scan, scope? } }`, `export/run { …, export: workbook, item }`. Tests: `backend/tests/test_plugin_mig_order.py`.
