<!-- The export utilities: how the tool writes a file for a person to download (an Excel workbook, an HTML page), so every export names, writes, keeps and downloads its file the same way, and every Excel workbook looks the same. Parent documents: dmt_impl_api.md (plugins), dmt_impl_ui.md (plugins of the app). Their users: dmt_impl_plugin_option_set_export_excel.md, dmt_impl_plugin_mig_table_order_excel.md, dmt_impl_plugin_er_diagram_html.md -->

# Export Files and Excel Workbooks

**An export is a file the tool writes for a person to take away**: an Excel list, an HTML diagram. What every export does the same way is written once, in the backend and in the app; an export of its own is then what it reads and what it writes in its file, nothing else.

```text
backend/dmt/util/export_file.py      the file: its name checked, written into the export folder, downloaded
backend/dmt/util/excel.py            an Excel workbook: its words and its font by language, its heading rows, its cells, its widths
backend/dmt/util/excel_sheet.py      a sheet laid out as a document a person reads: a title, sections, edged tables, many rows of one table
backend/dmt/util/fast_xlsx.py        a workbook of very many rows, written as its parts row by row (the rows a migration check found)
backend/dmt/util/excel_drawing.py    pictures drawn in a sheet as shapes of Excel: boxes with words, lines through points
app/frontend/src/plugins/export-file.jsx   the same rules of a name in the app, the download, the fields of a panel
app/frontend/src/graph/diagram-picture.js  a diagram the app draws, as a picture of boxes and lines for a file
```

| export | backend | app | what it writes with |
| --- | --- | --- | --- |
| option sets as Excel ([dmt_impl_plugin_option_set_export_excel.md](dmt_impl_plugin_option_set_export_excel.md)): a special export of the plugin *Option set listing* | `plugins/option-set-listing/python/option_set_workbook.py` | `src/plugins/option-set-listing/` | `head_write`, `cell_write`, `lines_wrap`, `width_unwrapped`; the rules of a file name (the file is never kept) |
| a migration order as Excel ([dmt_impl_plugin_mig_table_order_excel.md](dmt_impl_plugin_mig_table_order_excel.md)): a special export of the plugin *Migration order planning* | `plugins/mig-order-planning/python/mig_order_workbook.py` | `src/plugins/mig-order-planning/` | `SheetWriter`, `cell_write`, `word_of`; its views as pictures (`drawing_add`); the rules of a file name (the file is never kept) |
| the ER diagram as HTML ([dmt_impl_plugin_er_diagram_html.md](dmt_impl_plugin_er_diagram_html.md)): a special export of the plugin *ER diagram visualization* | `plugins/er-diagram-visualization/python/er_diagram_build.py` | `src/plugins/er-diagram-visualization/` | the rules of a file name (`.html`; the file is never kept) |
| a resource of Migration check input as Excel ([chk_impl_input.md](chk_impl_input.md#a-resource-as-excel)) | `check_input/input_excel.py` | `view/CheckInputPack.jsx` | `workbook_new`, the font by language, every cell a text; **laid out as the sheets of the design document** ([A sheet as a document](#a-sheet-as-a-document): a title, `■` sections, filled headings, edged cells, merged spans, the tables of values beside), not as a list to filter; the export file |

| a result of the plugin Query, of the plugin Table comparison ([dmt_impl_plugin_query.md](dmt_impl_plugin_query.md#a-result-as-excel), [dmt_impl_plugin_table_compare.md](dmt_impl_plugin_table_compare.md)) | `plugins/query/query_excel.py`, `plugins/table_compare/` | `plugins/query/`, `plugins/table-compare/` | `workbook_new`; **a sheet as a document** (`sheet_spec`, `sheet_write`, `rows_sheet_write` of `excel_sheet.py`); the export file |
| the rows a migration check found, side by side ([chk_impl.md](chk_impl.md#the-rows-as-an-excel-workbook)) | `check/check_excel_export.py` (Rust: `rust-check/src/excel_export.rs`) | `view/CheckExcelExport.jsx` | **the streaming writer** ([A workbook of very many rows](#a-workbook-of-very-many-rows)) with `word_of`, `text_width`, `font_of`, `sheet_name_safe`, `language_check`; the export file |

## The export file

> **A special export of a plugin of the framework is never kept** ([dmt_core_resource.md](dmt_core_resource.md#a-file-a-special-export): the option sets and a migration order as Excel, the ER diagram as HTML, since 2026-12-15): it is written where the person says, or answered as base64 and downloaded, and a record of it stays with the plugin. What follows is how the other exports keep theirs (a pack downloaded in a browser, the workbooks of Query, Table comparison and the input tool, a report), until they are special exports too.

**One export, one file of the export folder of the workspace, kept until removed by hand**, beside a sidecar saying the name a person gave it (and whatever else the export says of itself), so the reply of Activity downloads it again after the app is opened again:

```text
{project}/export/{folder}/{exportId}{extension}     written whole: to a temporary file, flushed, renamed
{project}/export/{folder}/{exportId}.json           { fileName, ... }
```

| backend (`dmt/util/export_file.py`) | |
| --- | --- |
| `file_name_check(name, extension, what)` | the name a person chose, its extension added; refused when it has `< > : " / \ \| ? *` or a control character, ends with a dot or a space, is a name Windows keeps (`CON`, `PRN`, `AUX`, `NUL`, `COM1`–`COM9`, `LPT1`–`LPT9`, with any extension), or is longer than 150 characters with its extension; `None`: the export's default name |
| `export_write(project, folder, data, extension, meta, exportId?)` | the file (bytes, or a text written as UTF-8) and its sidecar; answers the id |
| `export_read(project, folder, exportId, extension, nameDefault, missing)` | `{ fileName, mimeType, base64, meta }` of a file written before; an id is lowercase letters and digits only; `missing`: what is said when it is gone |

| app (`plugins/export-file.jsx`) | |
| --- | --- |
| `fileNameProblem(name, extension)` | the rules of `file_name_check`, so a name is refused before anything runs: `''` or a text to translate |
| `fileNameOf(text, fallback)` | the first name of a file, from the name of what it is of |
| `exportFileDownload(api, exportId)` | the file of a download api, saved by the browser under its name |
| `ExportFileNameField`, `ExcelLanguageField` | the fields of an export panel: the name, its extension said after it; the language of a workbook |

The bytes of a file never travel in a reply: the reply of an export says its id, and the panel (or the reply, later) asks the download api for it.

## Excel

**Every workbook of the tool is written by openpyxl, as a person reads and filters it** (`dmt/util/excel.py`; no Excel is needed on the machine), but the one that is too large for it ([A workbook of very many rows](#a-workbook-of-very-many-rows)):

| | |
| --- | --- |
| language | `en`, `ja` (`language_check`): the names of the sheets, the headings and the words of the cells; `word_of(labelsJa, language)` answers `word(text, **param)`, the text in that language with its `{name}` filled. The names of tables, columns and options are as they were read |
| font | by the language of the workbook (`workbook_new(description, language)`, `font_of`): Calibri in English, **Yu Gothic UI in Japanese**; every cell written takes it (`cell_write` reads it off its workbook), and so does a cell left empty (the first font of the workbook, without the scheme of the theme Excel would show instead); the words of its pictures too |
| heading row | `head_write`: bold white on dark blue (`263A50`), 22pt high, the rows under it frozen |
| cells | `cell_write`: in the font of the workbook, 11pt, wrapped, top aligned; **a text is always text**, so a name starting with `=` is never a formula |
| widths | measured as Excel shows a text (`text_width`, `char_size`): a wide (CJK) character as two, `W M w m @ %` as one and a half, a combining mark as none. `lines_wrap` breaks a text into the lines a column shows; `width_unwrapped` makes a column no line of which wraps |
| a table of rows | `SheetWriter(sheet, headings)`: rows written one after the other, a block of rows (a thing and a row per part of it) with its first cells merged down it, so a filter on another column keeps whole rows; each column as wide as its longest text, at most 60 characters |
| bands | `BAND_FILL` (light blue, white) for groups of rows told apart; `NOTE_FILL` (amber) for what is to be looked at |
| file | `workbook_new(description)`: what it was made of in its properties; `workbook_bytes(book)`; `file_name_check(name)`: the name with `.xlsx` |

## A sheet as a document

<a id="a-sheet-as-a-document"></a>**A workbook that is read rather than filtered is laid out as the sheets of the design document of the migration check** (`dmt/util/excel_sheet.py`; the doc page db-migration-doc draws them so): one look for every such workbook of the tool.

| | |
| --- | --- |
| a sheet said as rows | `sheet_spec(name, columnCount, rowList, noteList?)`: `('title', words)`, `('section', '■ …')`, `('text', words)` (running over the columns of the sheet), `('head', [cell…])`, `('body', [cell…])`, `None` (an empty row). A cell is its words, or `cell(words, span, align, bold, link)`; `UP` in a row runs the cell above down into it |
| written | `sheet_write(sheet, spec)`: the title large, the sections bold, the headings of a table filled (`DCE6F1`), every cell of a table edged, a value over several rows or columns merged, a cell naming another sheet a link to it, each column as wide as what it holds, a row whose words wrap as high as its lines, no grid lines; beside the sheet, the tables of the values a cell may hold (`noteList`) |
| many rows of one table | `rows_sheet_write(sheet, title, factList, headList, rowIter, alignList?, section?, lead?)`: the same look for a result of thousands of rows, written row by row with the styles made once: a title, a few facts (what, its value), the table with its heading frozen and a filter on it; a cell given as `{ w, fill?, bold?, color? }` is marked (a value that differs) |
| the name of a sheet | `sheet_name_safe(name, taken)`: none of the characters Excel refuses (nor their full-width forms), 31 characters at most, one the workbook has not yet |

Every cell is a text, in the font of the workbook. The resources of Migration check input, the results of the plugins Query and Table comparison are written with it; a workbook that is a list to filter keeps `SheetWriter`.

## A workbook of very many rows

<a id="a-workbook-of-very-many-rows"></a>**A result as large as the tables of a database is written row by row as the parts of the file, not through openpyxl** (`dmt/util/fast_xlsx.py`): openpyxl keeps every cell an object with its style, which for 150 000 rows of forty columns is minutes and gigabytes; the XML of a sheet written as its rows come, every text an inline string, into a zip, is seconds. **It is for that case alone**: a workbook of thousands of rows stays with `SheetWriter` or `rows_sheet_write`, and nothing written here is copied into another export.

| | |
| --- | --- |
| `FastWorkbook(language)` | its font by its language (`font_of`, the one rule of `excel.py`); `add_sheet(name, widths, freeze_row)`, `to_bytes()` |
| `FastSheet.append_row(cells, height?)` | cells `(value, style)`: a number is a number, anything else **a text, never a formula** (an inline string; a character XML refuses taken out, a text longer than a cell holds cut); `add_merge(ref)`, `add_hyperlink(cell, location)` (a link to a sheet), `set_autofilter(ref)` |
| styles | the `S_…` of the module, declared once (`_styles_xml`): the look of the sheets of the migration check side by side (a title, the heads of the two sides in the fills of a document sheet's heading, a value that differs red, one refused amber, the outcomes each in its color). Another export of very many rows adds its styles there |
| the rest | the words (`word_of` with a `LABELS_JA` of the export), the widths (`text_width` over the heads and the first rows: measuring every row is what it avoids), the name of a sheet (`sheet_name_safe`), the file (`export_file.py`) are those of every export |

The Rust version writes the same workbook with `rust_xlsxwriter` (`rust-check/src/excel_export.rs`), held to python cell for cell (`tests.test_rust_parity`: `workbook_said`).

## Pictures

**A diagram the app draws goes into a sheet as shapes of Excel**, not as an image: boxes with their words and lines through points, grouped as one picture a person moves, resizes and copies, crisp at any zoom, its words searchable. No image library is needed on either side.

```text
the app     a diagram (src/graph/)  ──diagramPictureOf──▶  { width, height, itemList }   in px, top left at 0, 0
               where the framework puts each card and each end of a line (diagramGeometryEstimateBuild),
               a line as its route goes, corners sharp; a text longer than its card ends in an ellipsis
                    │ sent with the request of the export
the backend  picture_check ──▶ drawing_add(data, sheet, [{ row, column, picture, name }], font)
               the workbook openpyxl saved, with a drawing part of its own: a group per picture, anchored
               at a cell (oneCellAnchor), a box a preset shape (rect, roundRect, ellipse), a line a freeform
```

| item | what it is |
| --- | --- |
| `box` | `x, y, width, height`, `shape`, `radius` (of a roundRect, in px whatever its size), `fill`, `line` (RRGGBB or none), `lineWidth`, `isDashed`, `align`, `paragraphList` (runs: `text`, `size` in px, `isBold`, `color`) |
| `line` | `pointList` ([[x, y]], two at least), `color`, `width`, `isDashed`, `isArrow` (a small triangle at its end) |

The items are drawn in their order: the backgrounds of the diagram (blocks, lanes, groups), its lines and their labels, its cards. A picture holds 40 000 items at most; its numbers are checked before anything is written. A px is 9525 EMU; a row of the default height 20 px (`PX_PER_ROW`): an export placing pictures one under another gives the rows they cover that height, whatever the font makes the default. The part is written into the zip openpyxl saved: the drawing, its relationship from the sheet (beside the comments of the sheet, when it has some), the element naming it in the sheet, its content type.

The tones of the framework are colors there (`PICTURE_TONE`): a light fill, its border, a strong color of a mark.

## Adding an export

- A special export of a plugin of the framework ([dmt_core_resource.md](dmt_core_resource.md#a-file-a-special-export)): an entry of `exportList` in its `plugin.yaml` (what it is an export of, what it gives, its parameters), a method `export_{id}` of its code answering the bytes, and its form in the app (`kind/kind-act.js` `exportRun`: written where the system's dialog says, or downloaded).
- Its name checked by `file_name_check` and, in its form, by `fileNameProblem` (`ExportFileNameField`); nothing of it is kept but its record.
- An Excel workbook through `dmt/util/excel.py`: made by `workbook_new(description, language)` (its font follows), its words in a `LABELS_JA` of its own read by `word_of`, its rows by `SheetWriter` (or `head_write` and `cell_write` where a sheet is laid out by hand). A style every workbook should take is changed there, not in one export.
- A diagram the app draws into a sheet: the app makes its picture (`diagramPictureOf`) and sends it with the request; the export checks it (`picture_check`) and draws it (`drawing_add`). An export given pictures says what its record keeps of them (`paramUnloggedList` of what it answers: none of them).
- Its form through `ExcelLanguageField`; every text through `t()`, with its Japanese.

## Tests

`backend/tests/test_check_excel_export.py` (the workbook of very many rows read back by openpyxl: its sheets, cells, merges, frozen rows, filter and links; a name with a quote and an ampersand; a text beginning with `=` a text), `backend/tests/test_plugin_option_set_listing.py` (a workbook read back: headings, rows, widths, row heights, a text never a formula; file names), `backend/tests/test_plugin_mig_order.py` (the workbook of an order, its font in Japanese, its views as groups of shapes, its matrix), `backend/tests/test_plugin_er_diagram.py` (the page, the viewer in it); `app/frontend/tests/database.test.mjs`, `tests/kind.test.mjs` (the menus of the page of a database, the acts over the one api).
