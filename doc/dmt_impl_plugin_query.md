<!-- The plugin Query: a database asked directly, in SQL (translated by sql2fetchxml) or in FetchXML; what it keeps (queries as files, results with their rows), how a query is made a FetchXML query and run page by page, a result kept with the query as it was, a result as an Excel workbook; its apis; its pages in the app. The mechanism it is a plugin of: dmt_core_plugin.md. Reading a FetchXML query from a database: dmt_impl_connection.md#fetchxml. Parent document: dmt_core_plugin.md -->

# The Plugin Query: Design

**Query asks a database directly and shows its rows.** A query is written in SQL or in FetchXML, kept to be asked again, and run on a database of the tool holding the plugin. What a run answered can be kept **with the query as it was**, looked at later, and handed on as an Excel workbook. It is a plugin of the mechanism ([dmt_core_plugin.md](dmt_core_plugin.md)): everything it keeps lies in the folder of its instance, and the one thing it asks of its host is a database.

```text
a query ── text (SQL | FetchXML), the database it is asked of (a reference), rows read at most
   │  run (what is written, saved or not)
   │     SQL ──▶ sql2fetchxml's translation ──▶ FetchXML ──▶ the database, page by page (Driver.fetch_page)
   ▼
a result ── the query as it was, frozen · the FetchXML sent · the columns · the rows (read by page)
   │  the latest of a query is replaced by its next run, unless a person keeps it
   ▼
kept ── under a name, until removed          ──▶ an Excel workbook: what was asked, the rows as shown, as held
```

| part | where |
| --- | --- |
| the plugin declared; what it keeps | `backend/dmt/plugins/query/__init__.py`, `query_store.py` |
| a query made a FetchXML query, and run | `query_run.py` |
| a result as an Excel workbook | `query_excel.py` |
| its apis | `query_api.py` |
| the app | `app/frontend/src/plugins/query/` (`QueryPage.jsx`, `QueryResult.jsx`, `query-act.js`, `query-data.js`, `i18n-ja.js`) |
| the Rust version of the app (its queries, runs and apis; the workbook still python's) | `rust-check-input/src/plugin_query.rs`; FetchXML read: rust-common `driver/fetchxml.rs`, `driver/local_fetch.rs` |

## What it keeps

```text
{instance}/query/{id}.yaml       a query (dmt.plugin-query/1)
{instance}/result/{id}/          a result (dmt.plugin-query-result/1: dmt_core_plugin.md#a-result), its rows in the set `row`
```

```yaml
format: dmt.plugin-query/1
id: hou1nbuoco                 # given by the tool
name: Units of Legacy          # a person's; a new one is Query 1, Query 2, …
description: ''
language: sql                  # sql | fetchxml
text: SELECT TOP 50 * FROM account
database: { type: database, id: hou1m82azg, name: S1 Legacy }   # a reference; absent: none chosen yet
rowMax: 1000                   # the rows a run reads at most; 0: every row the query answers
```

- **The database is a reference** ([What a plugin asks of its host](dmt_core_plugin.md#what-a-plugin-asks-of-its-host)): written by the tool with the name the database has then. Gone, the query is as it was, its node of the graph says so (`warning`), and a run is refused in words until another is chosen.
- **A query is made at once**, with a name of its own and a text to start from; nothing is asked first.
- A query removed takes the result of its last run with it; **the results kept stay**: each holds the query as it was.

## A run

**A query is made a FetchXML query, then read page by page** (`query_fetch`, `query_run`):

| written in | becomes | what keeps it from running |
| --- | --- | --- |
| `sql` | the translation of sql2fetchxml ([s2f_impl_translate.md](s2f_impl_translate.md): `sql_translate`), its names looked up in what was read of the database when the reference finds one | the problems of the translation, each with its place in the text: an error of the statement, or valid SQL beyond FetchXML |
| `fetchxml` | itself, once it is well formed and holds an `<entity name>` | what is not well formed, with its line |

- **What is run is what is written**, saved or not: `plugin/query/run { id?, query? }` takes the query kept, or the one given as it is being written (`id` then naming the query it is a draft of, the owner of the result). Run never saves.
- **A run reads until the query answers no more, or until `rowMax` rows**; stopped by the limit, the result says more follow (`isMore`). A query with `top` answers its rows at once.
- **The columns of a result** are those the query names, in its order (the alias of a linked table before its columns, an alias given to an attribute or an aggregate as it is), then whatever else a row answered (a query of every column names none; the id of the row, always answered, stands last unless the query names it). Each with the display name and the type read of its column, when the database was read.
- **A row keeps two things** (`{ v, t }`): the values as the database holds them, and what it shows for those that are not what they hold (the label of an option, the primary name of what a lookup refers to: the formatted values of the Web API).
- What the database refuses is the state of the result (`failed`, with what it said), never an exception.

## A result kept

**A result holds the query as it was** (`query`: its name, text, language, description, `rowMax`), the database by its name, the FetchXML sent, its columns, its rows, and follows nothing. `plugin/query/result/keep { id, name }` keeps it until a person removes it; kept results are listed on the landing page of the plugin and under their query, and are nodes of the graph (`{plugin}/result/{id}`, renamed by the pencil like any resource).

## A result as Excel

**A workbook a person hands on** (`query_excel.py`), in the look of the documents of the tool ([A sheet as a document](dmt_impl_export_file.md#a-sheet-as-a-document)), in Japanese or English:

| sheet | holds |
| --- | --- |
| クエリ / Query | what was asked: name, database, table, when, state, rows (saying when more follow), columns, what it is written in; the text as written; the FetchXML sent (of SQL) |
| 結果 / Result | the rows: a column a column of the query, headed by its display name over its key; values **as the database shows them**; numbers at the right; the heading frozen, a filter on it |
| 保持値 / Values held | the same rows **as the database holds them** (the number of an option, the id a lookup holds); only when some value is shown otherwise than it is held |

Every cell is a text (a name starting with `=` is never a formula). Written where the system's dialog says (the app), or into `export/plugin-query/` and downloaded by its id (a browser).

## The apis

Each takes `host` and `instance` ([The apis](dmt_core_plugin.md#the-apis)).

| | |
| --- | --- |
| the instance | `plugin/query/home` (its queries each with its database resolved and its results, its results, the databases to ask, the defaults) |
| queries | `plugin/query/get { id }`, `/create { name?, data? }`, `/update { id, patch }`, `/duplicate { id }`, `/remove { id }` |
| the FetchXML of a query | `plugin/query/translate { id? \| query }` (nothing is run) |
| a run | `plugin/query/run { id?, query?, isWait? }` → its result, `running` |
| results | `plugin/query/result/list { owner?, isKept? }`, `/get { id }`, `/rows { id, offset, limit }` → `{ rowList: [{ v, t }], offset, total }`, `/keep { id, name }`, `/remove { id }`, `/cancel { id }` |
| Excel | `plugin/query/result/excel { id, language, path? \| fileName? }`, `/result/excel/download { exportId }` |

## In the app

| path | page |
| --- | --- |
| `{plugin}` | the queries (name, written in, database, last run, rows, results kept, changed; ⋯: *Duplicate*, *Remove…*), the results kept, where it is kept; *New query* makes one and opens it |
| `{plugin}/query/{id}` | **the query**: the database asked, the rows a run reads at most, what it is written in (*SQL \| FetchXML*, a state marked, not a button), its text (the code editor, its problems underlined and listed under it with their place, its height dragged and remembered), *The FetchXML sent…*; **what it answered** (below); its results kept |
| `{plugin}/result`, `{plugin}/result/{id}` | the results kept; one: its rows, and the query as it was, read only |

- **A draft until saved**: what is typed, chosen or switched is a draft (*Not saved* beside the title) until *Save* (Ctrl/⌘+S); *Discard* gives back what is kept. *Run* (Ctrl/⌘+Enter) runs the draft and never saves. *Run* greyed out says why: no text, no database, a database that is gone, a text that is no query.
- **What it answered** (`ResultView`): its state, how many rows of how many columns, when, of which database; while it runs, how far it is and *Stop*; **the rows a page at a time** (`PagerBar` of the kit: the page before and after, the first and the last, the rows a page holds, remembered as `plugin.pageLimit`), a column headed by its display name over its key, a value as the database shows it, numbers at the right; **a click on a row shows it whole**, column by column, with what the database holds where that differs. *Keep this result…* (a name, proposed from the query and the time), *Excel…* (the language of the workbook, remembered as `plugin.excelLanguage`).
- A database that is gone is said under the controls, and stays chosen (*… (not here any more)*) until another is.

## Tests

`backend/tests/test_plugin_query.py`: a query made at once, kept as a file, its database written as a reference, in the graph, renamed by its path; a query made a FetchXML query (SQL translated with its problems, FetchXML taken as it is, what is no query not run); a run read by page, the result nobody kept replaced, a result kept holding the query as it was after the query is changed and removed; the rows read at most; what the database refuses said; a database that is gone tolerated; the workbook read back. Reading a FetchXML query from the local database and through the Web API: `tests/test_plugin.py` (`TestFetchXml`).
