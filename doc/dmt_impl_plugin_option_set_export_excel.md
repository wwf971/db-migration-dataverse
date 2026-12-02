<!-- The option-set Excel export: a built-in plugin, its workflow, its rules. Parent documents: dmt_impl_api.md (plugins), dmt_impl_ui.md (plugins of the app) -->

# The Option-Set Excel Export: Design

**The export turns one saved scan of a database's option sets into one `.xlsx` file**, a list a person reads, filters and hands on: each option set on a row, with its display name, logical name, type (global or local), its values with their labels, and the table columns using it. It is a built-in plugin: one module in the backend (`backend/dmt/plugins/option_set_excel.py`) and one in the app (`app/frontend/src/plugins/option-set-excel.jsx`), each registered by its layer's plugin index. The core of the tool knows nothing of Excel; it only renders what the plugin contributes.

```text
the page of a database
  Option sets ⤓                     the download menu beside the heading (PluginActionMenu)
     └ Export as Excel              an action of the plugin, in the slot database / option-sets
          │
          ▼
  the export panel                  which scan and version, language, rows, columns, file name
          │ store.messageSend('database.option-sets.export', '/database/{id}', param)
          ▼
  export_run                        (scan first, if asked) → read one version → workbook → file
          │
          ▼
  {project}/export/option-set-excel/{exportId}.xlsx  (+ {exportId}.json: its file name)
          │
          ▼
  the reply in Activity             counts, source version, Download Excel (again, any time)
```

## Principles

**1. One export, one version of one scan.** An export reads exactly one saved version of one scan data item, named by the person, and says which in its reply and in the workbook's properties (`database=…; item=…; version=…; read=…`). It never joins canvases, nor lists read at different times: what a row says was all read together.

**2. Looking costs nothing; reading is asked for.** Opening the panel and exporting a saved version use no connection. Scanning again first is a box the person ticks; the export then pins the version that scan made, while it still holds the scan lock. A scan that fails exports nothing: never the older data in its place.

**3. Nothing is cut, nothing is turned into something else.** Every option and label is in the file, however long: a set taller than Excel lets a row be continues on the next rows. Every cell is text, so a name or a label starting with `=` is never a formula. The logical name and the labels keep their text as read, so they can be copied out of a cell as they are.

**4. A plugin, not a feature of the core.** Its apis, its action, its panel and its reply are all registered by the plugin; the scan it reads is the core's option-set scan, whose parameters say what each version holds. A second export (another format, another list) is another action in the same slot: it appears in the same menu without the page changing.

## The scans it reads

All option-set scans are one action, `scan-choice-list` (*Scan: option sets*), saving versions of one data item, `choice-list`. What a version holds depends on two parameters of the scan run that made it:

| parameter | values | reads |
| --- | --- | --- |
| `scope` | `global` (default), `all` | the global sets only; or with the local sets of every table: picklist, state, status, multiselect and Yes/No columns |
| `columns` | `false` (default), `true` | whether each set records the table columns using it (`usageList`) |

The default (global, no columns) is one request. Any other combination reads the option-set columns of every table, the same requests whichever it is; `isBoolean` and the labels in every language the database has (`displayNameByLanguage`, `labelByLanguage`, by LCID) come with them. Each version keeps its parameters in its data (`scan`) and at the end of its note: `read from the database: 2778 -all-cols` (`-global-nocols`, `-global-cols`, `-all-nocols`, `-all-cols`). The note, not the file name, carries them: the files of a data item are named by the asset layer of react-doc (`{versionId}.json`). The tool lists every version and reads its parameters from its note, so the versions are told apart in the software, not by the data item they are in.

A version without a tag was saved before the scan had parameters: one of `choice-list` is global, without columns; one of `option-set-list`, the data item of the complete scan of earlier versions of the tool (still read, no longer made), is all, with columns when every set has `usageList`.

On the page of a database the button of the scan (*Read global option sets*, and the row of the scan in *Scans and canvases*) runs it with the defaults; the menu beside it runs it with one of the three other combinations (`paramChoiceList` of the action). How the scans are read from Dataverse: [dmt_impl_connection.md](dmt_impl_connection.md); how a scan keeps its versions: [dmt_impl_schema.md](dmt_impl_schema.md#the-object-of-a-database).

## What can be chosen

| choice | values | default |
| --- | --- | --- |
| version (`itemKey`, `version`) | a saved version, of `choice-list` or (earlier) `option-set-list`; anything else is refused | the panel: the newest; the api: the head of `itemKey` (`choice-list`) |
| scan again first (`refresh`) | true, false; a scan with what the export needs: `all` when local rows are asked for, `columns` when a *Used in* column is | false |
| language (`language`) | `en`, `ja`: the headings, the type, and the labels where the scan has them in that language (else their text as read) | the language of the app |
| rows (`kinds`) | `global`, `local`, at least one; only those the version holds (`local` needs scope `all`) | all the version holds |
| Yes/No sets (`excludeBoolean`) | leave out two-option (Yes/No) sets | the panel: ticked; the api: false |
| the option sets exported (`choiceScope`) | none (every set of the version), or an option set scope of the database, the whole of it or some of its groups, matched against the version exported; the reply says it (`choiceScope`: the scope, how many of how many) ([Narrowing a view](dmt_core_scope.md#narrowing-a-view)). A scope keeping no set of the version is refused | none |
| columns (`columns`) | an ordered subset of `displayName`, `name`, `type`, `values`, `usageTable`, `usageColumn`, at least one, no repeats; the last two only from a version scanned with columns | `displayName`, `name`, `type`, `values`; the panel adds `usageTable` and `usageColumn` when the newest version has columns |
| file name (`fileName`) | a Windows file name; `.xlsx` added when missing | the panel: `option-sets-{database}-{yyyymmdd-hhmm}`; the api: `option-sets-{exportId}.xlsx` |

The panel lists every version as `time · version · parameters`. While a *Used in* column is chosen, versions without columns are listed but cannot be chosen; when the chosen one has none, the panel says so and *Export* waits for another version, a re-scan, or the *Used in* columns left out. The api refuses the same rather than writing empty columns.

The columns are put in order in a `ReorderTable` ([Pieces](dmt_impl_ui.md#pieces)): a handle to drag, up and down buttons, the arrow keys. A file name is refused, in the panel before anything runs and again by the api, when it has `< > : " / \ | ? *` or a control character, ends with a dot or a space, is a name Windows keeps (`CON`, `PRN`, `AUX`, `NUL`, `COM1`–`COM9`, `LPT1`–`LPT9`, with any extension), or is longer than 150 characters with `.xlsx`.

**Yes/No sets.** In Dataverse a Yes/No column (Boolean, formerly *Two options*) is a type of its own: its values are always 0 and 1, and only its labels can be renamed. A choice column with two options is not one, and stays. The complete scan records which is which (`isBoolean`: the Boolean cast of a table's attributes, and `OptionSetType` of a global set), and the export goes by that. A version without it (the default scan, or one saved before) is judged by its values: a set of exactly the values 0 and 1 is taken for a Yes/No set, except `*_statecode`, whose Active/Inactive often has just those. A choice column whose two values happen to be 0 and 1 is then left out too; scanning again makes the export exact.

**Where a set is used.** A scan with `columns` notes, while it reads the option-set columns of every table, each one on its set (`usageList`: `table`, `column`, and their display names in every language, `tableDisplayName[ByLanguage]`, `columnDisplayName[ByLanguage]`). A global set gets every column using it, an unused one none; a local set belongs to its one column. Drivers without a Web API of their own take the same from the schema they read (`choice` of a column). The columns *Used in: table* and *Used in: column* write one use a line, line for line: the table, `table display name(table logical name)`, and its column, `column display name(column logical name)`, the display names in the language of the export (only the logical name when a display name is empty). Each is as wide as its longest line, so no name is broken over two lines.

## The workbook

| | |
| --- | --- |
| sheet | one, *Option sets* (選択肢セット) |
| heading row | bold white on dark blue (`263A50`), 22pt high, frozen, with an auto filter over the table |
| order of rows | global sets first, then local; by logical name within each, case ignored |
| type | *Global* / *Local* (グローバル / ローカル) |
| values and labels | one option a line, `{value}: {label}` |
| used in | two columns, one use a line in both: `{table name}({table})` and `{column name}({column})` |
| cells | 11pt in the font of the language (Calibri; Yu Gothic UI in Japanese), text, wrapped, top aligned; widths 34 / 34 / 14 / 70 characters, and the *Used in* columns as wide as their longest line (at least 30, at most Excel's 255) |
| row height | the most lines in a cell of the row × 16 + 4 points, counted as Excel would wrap them: a wide (CJK) character as two, `W M w m @ %` as one and a half |
| a set taller than 25 lines | continues on the next rows, 25 lines each (Excel stops a row at 409 points): the lists (values, the two *Used in* columns, which stay line for line) go on where they stopped, the other cells are repeated; nothing is truncated |

The file is written whole by rename, after a flush to the disk, so a file of the folder is always complete.

## Apis and the action

| | |
| --- | --- |
| `option-set-excel/input { id }` | `versionList` (every saved version, the newest first: `itemKey`, `versionId`, `time`, `note`, `isHead`, `scope`, `columns`), `canScan`, `columnList` |
| `option-set-excel/export { id, itemKey?, version?, language?, columns?, kinds?, refresh?, fileName?, excludeBoolean?, choiceScope? }` | the export itself: `exportId`, `fileName`, `optionSetCount`, `rowCount`, `scan` (the parameters of the version read), `database`, `itemKey`, `version`, `timeRead`, `language`. Every parameter is checked before anything connects |
| `option-set-excel/download { exportId }` | `fileName`, `mimeType`, `base64` of a file exported before; an id is lowercase letters and digits only. An export from before file names could be chosen has no `.json` beside it and is named `option-sets-{exportId}.xlsx` |
| action `database.option-sets.export` | the same parameters, sent to `/database/{id}`; its reply is the component `option-set-excel` with the result of the export, never the bytes of the file ([dmt_impl_message.md](dmt_impl_message.md)) |

The exports of a workspace stay in `{project}/export/option-set-excel/` until removed by hand, so a reply in Activity downloads its file again after the app is opened again.

## Files

| file | what it holds |
| --- | --- |
| `backend/dmt/plugins/__init__.py` | the plugins of the backend, loaded by the registry after the apis |
| `backend/dmt/plugins/option_set_excel.py` | the reading of the earlier complete scans (`register_list_kind`), the versions with their parameters (`version_list_of`), the parameters and their checks, `is_boolean_choice`, the workbook (`workbook_bytes`), `export_run`, the apis, the action |
| `backend/dmt/util/excel.py`, `backend/dmt/util/export_file.py`, `app/frontend/src/plugins/export-file.jsx` | what every export shares: the heading row, the cells, how wide a text is and where it wraps; the file name and its rules, the file written and downloaded; the fields of the panel ([dmt_impl_export_file.md](dmt_impl_export_file.md)) |
| `backend/dmt/schema/database_object.py` | the option-set scan and its parameters (`choice_scan_param`, `choice_scan_tag`, `paramChoiceList` of the action), and the scans' exact versions |
| `backend/dmt/driver/webapi.py` | `choice_all_list`: the complete scan from Dataverse, with `isBoolean` and `usageList` |
| `backend/dmt/driver/base.py` | `choice_all_list` of the other drivers, `usageList` from the schema |
| `app/frontend/src/plugins/index.jsx` | the plugins of the app: their actions (`PluginActionMenu`), dialogs and reply components |
| `app/frontend/src/plugins/option-set-excel.jsx` | the panel (`ExcelDialog`), the reply (`ExcelResult`) |
| `@wwf971/react-comp-misc/mui/ReorderTable.jsx`, `@wwf971/react-comp-misc/mui/index.jsx` (`ActionMenu`, `Section.titleAction`) | the pieces the panel and the menu are made of |
| `react-doc-package/db-migration-tool/type.yaml` | the kind `option-set-list` of the database type, kept for the versions saved by earlier tools |
| `backend/tests/test_option_set_excel.py`, `app/frontend/tests/database.test.mjs` | its tests |

openpyxl (`backend/requirements.txt`) writes the workbook; no Excel is needed on the machine, and the app checks for it when it looks for a python ([dmt_impl_ui.md](dmt_impl_ui.md#the-start)).

## Changing it

- A new parameter is checked in `export_run` before the scan, so a wrong one never costs a connection; give it a default that keeps what the api did before, and let the panel choose its own default.
- A new column is a line of `COLUMNS` (its heading and width), its value in `workbook_bytes`, and its Japanese heading in `LABELS_JA`; a column holding a list, one item a line, is in `LIST_COLUMNS` too. How a heading or a cell looks, how a width is measured, is the Excel utilities' (`dmt/util/excel.py`), shared by every workbook: changed there, not here.
- What the export needs from a scan is a parameter of the option-set scan, said in the tag of each version; a version without a tag must still export, by a rule said here. The default scan stays one request, and the reads of tables into canvases stay as they are.
- Another export is another action in the slot `database` / `option-sets` of a plugin, with its own dialog and reply component; it appears in the menu by itself.
- Every text of the panel through `t()`, with its Japanese in `i18n-ja.js` in the same change. Run `tests.test_option_set_excel` and the frontend tests; open the panel against a project of example data (never a real database) and drag a column with the panel short enough to scroll.
