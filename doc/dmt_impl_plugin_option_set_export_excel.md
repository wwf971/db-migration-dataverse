<!-- The option-set Excel export: a built-in plugin, its workflow, its rules. Parent documents: dmt_impl_api.md (plugins), dmt_impl_ui.md (plugins of the app) -->

# The Option-Set Excel Export: Design

> **Since 2026-12-15 this is the special export `workbook` of the plugin *Option set listing*** (`plugins/option-set-listing/`, [dmt_core_resource.md](dmt_core_resource.md#a-file-a-special-export)): it is written of an option set scan result found by type (the one a database holds, at its head or a version, or one loaded from a file), through the one api (`export/run`). **What changed with it**: the export never scans (*Scan again first* is gone: the option sets are scanned on the page of the database, then exported); the file is never kept (written where the person says, a record of it with the plugin); there is no `option-set-excel/*` api, no request `database.option-sets.export`, no file in `{project}/export/`, and the versions saved by tools before the scan had parameters (the kind `option-set-list`) are no longer read. The workbook itself, its rows and columns and what a scan result holds are as this document says; where it says *a saved scan version*, read *an option set scan result (a version of it)*.

**The export turns one saved scan of a database's option sets into one `.xlsx` file**, a list a person reads, filters and hands on: each option set on a row, with its display name, logical name, type (global or local), its values with their labels, and the table columns using it. It is a special export of the plugin *Option set listing*: its code in the plugin's folder (`plugins/option-set-listing/python/`), its form in the app (`app/frontend/src/plugins/option-set-listing/`). The core of the tool knows nothing of Excel; it only draws what the plugin adds to a menu place.

```text
the page of a database               Download option sets ▸ Export as Excel (a menu place of its option sets)
the page of the plugin               Export as Excel…
     └ the form                      an option set scan result (a version of it, with what it was scanned with), the
          │                            language, the rows, the columns in order, an option set scope, the file name
          │ export/run { resource: option-set-listing, export: workbook, item: the scan result, input: { scope? },
          │              param: { language, columns, kinds, excludeBoolean, groupList? }, to? }
          ▼
  export_workbook                    the scan result handed over → workbook; nothing is read from a database
          │
          ├─ to: the file the person chose (the app)        └─ base64, downloaded (a browser)
          ▼
  a record of the export             {workspace}/plugin/option-set-listing/export/{id}.yaml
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
| `item/find { type: dmt.option-set-scan/1 }` | the scan results there are: of every database of the workspace and those loaded; each with its versions (`versionList: [{ version, time, isHead, scan: { scope, columns } }]`) and what its head was scanned with (`summary.scan`) |
| `export/run { resource: { kind: option-set-listing, id: option-set-listing }, export: workbook, item: {the scan result, version?}, input: { scope? }, param: { language?, columns?, kinds?, excludeBoolean?, groupList?, fileName? }, to? }` | the workbook written: `fileName`, `mediaType`, `size`, `summary` (`optionSetCount`, `rowCount`, `scan`, `timeRead`, `choiceScope?`), `record`. What the scan result does not hold is refused (local sets of a global scan, *Used in* of a scan without table columns) |
| `export/record/list { resource }` | what was written before |

Declared in `plugins/option-set-listing/plugin.yaml`; the one api: [dmt_core_resource.md](dmt_core_resource.md#one-api).

## Files

| file | what it holds |
| --- | --- |
| `plugins/option-set-listing/python/option_set_workbook.py` | the columns and their checks (`parameters_checked`), `is_boolean_choice`, the workbook (`workbook_bytes`) |
| `plugins/option-set-listing/python/option_set_listing.py` | the special export: what a scan result holds held against what is asked, the scope, the file name |
| `backend/dmt/util/excel.py`, `backend/dmt/util/export_file.py`, `app/frontend/src/plugins/export-file.jsx` | what every export shares: the heading row, the cells, how wide a text is and where it wraps; the rules of a file name; the fields of the form ([dmt_impl_export_file.md](dmt_impl_export_file.md)) |
| `backend/dmt/schema/database_object.py` | the option-set scan and its parameters (`choice_scan_param`, `choice_scan_tag`, `paramChoiceList` of the action), and the scans' exact versions |
| `backend/dmt/kind/core_database.py` | the scan result as an item of the database, its versions with what each was scanned with |
| `backend/dmt/driver/webapi.py`, `backend/dmt/driver/base.py` | `choice_all_list`: the complete scan, with `isBoolean` and `usageList` |
| `app/frontend/src/plugins/option-set-listing/` | the form (`OptionDialogs.jsx`), the page of the plugin, its acts |
| `app/frontend/src/kind/ItemSelectField.jsx`, `kind/kind-act.js` | a scan result chosen among what is found; a special export written |
| `@wwf971/react-comp-misc/mui/ReorderTable.jsx`, `@wwf971/react-comp-misc/mui/index.jsx` (`ActionMenu`, `Section.titleAction`) | the pieces the form and the menu are made of |
| `backend/tests/test_plugin_option_set_listing.py`, `tests/test_option_set_scan.py`, `app/frontend/tests/database.test.mjs` | its tests; those of the scans |

## Changing it

- A new parameter is declared in `paramSchema` of the special export (`plugin.yaml`) and checked there before anything is written; give it a default that keeps what the export did before, and let the form choose its own default.
- A new column is a line of `COLUMNS` (its heading and width), its value in `workbook_bytes`, and its Japanese heading in `LABELS_JA`; a column holding a list, one item a line, is in `LIST_COLUMNS` too. How a heading or a cell looks, how a width is measured, is the Excel utilities' (`dmt/util/excel.py`), shared by every workbook: changed there, not here.
- What the export needs from a scan is a parameter of the option-set scan, said in the tag of each version; a version without a tag must still export, by a rule said here. The default scan stays one request, and the reads of tables into canvases stay as they are.
- Another export is another special export of a plugin, with an entry in the menu place `database` / `option-sets` (`actions` of its panel) and its own form; it appears in the menu by itself.
- Every text of the panel through `t()`, with its Japanese in `i18n-ja.js` in the same change. Run `tests.test_plugin_option_set_listing` and the frontend tests; open the panel against a project of example data (never a real database) and drag a column with the panel short enough to scroll.
