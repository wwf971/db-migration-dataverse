<!-- The migration order as an Excel workbook: a built-in plugin, its workbook, its rules. Parent documents: dmt_impl_api.md (plugins), dmt_impl_ui.md (plugins of the app, the migration order); the option-set Excel export (dmt_impl_plugin_option_set_export_excel.md) is its sibling; both write through the export utilities (dmt_impl_export_file.md) -->

# The Migration-Order Excel Export: Design

**The export writes one migration order, computed before and kept under its database, as one `.xlsx` file**: the tables in the order they are migrated in, level by level, each with what it looks up and where that stands, the cycles with the lookups deferred to a second pass, and the tables looked up from outside; **and a sheet drawing the order: the views of its page as shapes of Excel, and its lookups as a matrix**. It is a built-in plugin: one module in the backend (`backend/dmt/plugins/mig_table_order_excel.py`) and one in the app (`app/frontend/src/plugins/mig-table-order-excel.jsx`), each registered by its layer's plugin index. Its sheets, its cells and its file are written by the export utilities of the tool ([dmt_impl_export_file.md](dmt_impl_export_file.md)). What an order is and how it is computed: [dmt_core_database.md](dmt_core_database.md).

```text
the page of a migration order        the download menu beside Remove (PluginActionMenu, slot table-order / order)
the overview of its database         a command of the order (Export as Excel…)
     └ the export panel              language, file name; the views of the order drawn in that language as pictures
          │                            (tableOrderPictureListBuild → diagramPictureOf)
          │ store.messageSend('database.order.export', '/database/{id}', { order, language, fileName, pictureList })
          ▼
  export_run                         the order as kept → workbook → file; nothing is read from the database
          │
          ▼
  {project}/export/mig-table-order-excel/{exportId}.xlsx  (+ {exportId}.json: its file name, database, order)
          │
          ▼
  the reply in Activity              counts, Download Excel (again, any time)
```

## Principles

**1. The order as kept, never computed again.** The workbook says what the page of the order shows: the same levels, cycles and lookups, read from the order kept (`TableOrderStore.get`). No connection, no scan; the workbook's properties name the database, the order and when it was planned.

**2. Read by a person, filtered by Excel.** A table is a block of rows, a lookup a row: its identity (place, level, cycle, both names) merged down its block, so a filter on any lookup column keeps whole rows. Every name is text, never a formula.

**3. Both names, always.** A table and a column are written by the name people read and by their logical name, in two columns side by side.

**4. The views as the app draws them.** A view is laid out by the app (its arrangers are JavaScript); the app sends what it drew, and the workbook draws exactly that, as shapes a person moves and copies. Without pictures (the api called by another program) the sheet holds the matrix alone, which the backend makes itself.

## The workbook

| sheet (Japanese) | rows | columns |
| --- | --- | --- |
| *Summary* (概要) | what the order is (its name, the database, what it was computed from, the scope, when it was planned), its figures (tables, levels, cycles, tables in cycles, lookups deferred, tables looking themselves up, tables looked up from outside), then a line per level | label, value; then level, tables, of them in cycles |
| *Visualization* (可視化) | **the matrix of the lookups** at its top (below), then **the views of the page of the order, a group of shapes each** under its caption: *Levels* (every table of a level shown: nothing in a file opens the rest), *With lookups* (when the page offers it), *Swimlanes* | the shapes stand over the rows they cover, which are given one height |
| *Order* (移行順序) | **a block per table in the order they are migrated in, a row per lookup** (a table looking nothing up has one row). Its lookups in this order: to an earlier level (by level), within its cycle, to itself, to a table outside the order | #, level, cycle, table, its logical name (these five merged down the block), lookup column and its logical name (*an N:N relationship* for one), the table looked up and its logical name, **where it stands** (*an earlier level: Level 2*, *the same cycle*, *itself*, *outside the order: there already*), **written** (*with the row*, *deferred: a second pass*), required |
| *Cycles* (循環) | a block per cycle, its tables in the order they are written, a row per lookup deferred (*none* when it has none) | cycle (with how many tables) and level, merged down the block; place in the cycle, table, its logical name, merged down the table; the lookup deferred and its logical name, the table it waits for and its logical name, required |
| *Looked up from outside* (順序外の参照先) | a block per table looked up that is not among those ordered (taken to be there already), a row per column looking it up | table, its logical name (merged); the table looking it up, its logical name, the column, its logical name |

| | |
| --- | --- |
| heading row, cells, widths | as every Excel export of the tool writes them (`SheetWriter` of `dmt/util/excel.py`): bold white on dark blue, frozen; 11pt, text, wrapped, top aligned; each column as wide as its longest text, at most 60 characters |
| font | Calibri in English, Yu Gothic UI in Japanese: the cells and the words of the pictures |
| bands | the blocks of a level alternate light blue and white by level (`BAND_FILL`); a cell of a cycle (and, on *Cycles*, every other table) amber (`NOTE_FILL`) |
| language | `en`, `ja`: the sheet names, headings and the words of the cells (`LABELS_JA`, through `word_of`); the names are as read |

### The matrix

**A row and a column per table, in the order they are migrated in** (`matrix_write`): its place, its level, both its names at the left of a row; its name standing up over a column, its place under it. **A dot where the table of the row looks up the table of the column**, red when the lookup is deferred to a second pass; a comment on the cell names the two tables and the columns, both names. So every lookup stands under the diagonal (grey), but those within a cycle and a table looking itself up.

| | |
| --- | --- |
| levels | divided by thick lines across the matrix, its rows and its columns; the whole framed |
| a cycle | a cross: its rows and its columns bright amber (`CROSS_FILL`) across the matrix, lighter (`CROSS_CENTER_FILL`) where they cross, where its tables look one another up |
| size | only the cells holding something are written (a dot, a band, a line), so a matrix of a thousand tables stays a few thousand cells; Excel's 16 384 columns are its bound |

The page of the order draws the same matrix (the view *Matrix*, [dmt_impl_ui.md](dmt_impl_ui.md#the-migration-order)) while its tables are few enough to be drawn.

The lookups of a table outside the order are listed by column (`externalList[].columnList` of the order: the table, the column, both names, whether required). An order computed before kept only the tables (`byList`): its rows have the table and no column.

## Apis and the action

| | |
| --- | --- |
| `mig-table-order-excel/export { id, order, language?, fileName?, pictureList? }` | the export itself (`pictureList`: `[{ id: level / lookup / lane, picture }]`, each view once, drawn in that order: [Pictures](dmt_impl_export_file.md#pictures)): `exportId`, `fileName`, `database`, `order`, `name`, `time`, `tableCount`, `levelCount`, `cycleCount`, `rowCount` (rows of *Order*), `language`. The file name is checked by the rules of every export (`file_name_check`); without one, `migration-order-{exportId}.xlsx` |
| `mig-table-order-excel/download { exportId }` | `fileName`, `mimeType`, `base64` of a file exported before; an id is lowercase letters and digits only |
| action `database.order.export` | `{ order, language?, fileName?, pictureList? }` sent to `/database/{id}`; the log keeps the ids of the pictures, not their shapes (`param_logged`); its reply is the component `mig-table-order-excel` with the result of the export, never the bytes of the file ([dmt_impl_message.md](dmt_impl_message.md)) |

The exports stay in `{project}/export/mig-table-order-excel/` until removed by hand, so a reply in Activity downloads its file again after the app is opened again.

## Files

| file | what it holds |
| --- | --- |
| `backend/dmt/plugins/mig_table_order_excel.py` | the workbook (`workbook_bytes`), the sheet Visualization (`visualization_write`, `matrix_write`, `pictures_check`), `export_run`, the apis, the action |
| `backend/dmt/schema/mig_table_order.py` | the order it reads, its `externalList` with the columns looking each table up |
| `backend/dmt/util/excel.py`, `backend/dmt/util/excel_drawing.py`, `backend/dmt/util/export_file.py` | how a sheet and its cells are written; pictures as shapes; the export file, its name, its download |
| `app/frontend/src/graph/mig-table-order-scenes.js` (`tableOrderPictureListBuild`), `graph/diagram-picture.js` | the views of the order as pictures |
| `app/frontend/src/plugins/mig-table-order-excel.jsx`, `plugins/export-file.jsx`, `plugins/index.jsx` | the panel, the reply, the action in the slot `table-order` / `order`; the fields and the download every export shares |
| `app/frontend/src/view/MigTableOrder.jsx`, `view/DatabaseOverview.jsx`, `graph/database-scenes.js` | where it is asked for: the menu of the page, the command of an order in the overview |
| `backend/tests/test_scope.py` (`TableOrderCase`), `app/frontend/tests/scope.test.mjs` | its tests: a block per table, a row per lookup, the cycles, both names, the font in Japanese; the views as groups of shapes, the matrix (a dot, a comment, the lines of the levels, the cross of a cycle); the pictures of the views |

## Changing it

- A new column is a heading in the list of its sheet, its value in each row, and its Japanese in `LABELS_JA`; keep the identity of a block in the first columns, merged.
- What the workbook says comes from the order as kept; what an order does not keep is added to the order (`mig_table_order.py`, with a fallback for orders kept before), never read again at export.
- Every text of the panel through `t()`, with its Japanese in the same change. Run `tests.test_scope` and open a file exported from the example.
