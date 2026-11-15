<!-- sql2fetchxml: the T-SQL texts kept on their own: versions numbered once, the queries bound to a version, frozen; saving in place or as a new version; what is removed when. Parent document: s2f_impl.md -->

# sql2fetchxml, the T-SQL Texts: Design

`dmt/sql2fetchxml/tsql_store.py` (`TsqlStore`, a `QueryStore` with the texts); the queries read their source in `query_store.py`.

A query kept is a conversion: a text and what it is written as (a FetchXML query, a C# program, a JavaScript program). Its text is **written in the query itself**, or **taken from a T-SQL text kept on its own**: a text with versions, which any number of conversions take their text from, each from the version it chose.

```text
T-SQL text  Course survey batch            the query bound to a version reads it, frozen
  v3  current ◂┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄  Survey answers (Node.js)    written as a JavaScript program
  v2          ◂┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄  Survey answers (C#)         written as a C# program
  v1          bound to none: it can go
```

## What it is

| what | where it is | |
| --- | --- | --- |
| the **text** | a data item of the object of the queries (kind `tsql-text`, key `tsql.{id}`, folder `item/main/tsql/{itemId}/`) | its versions are the versions of the item, as the asset layer keeps them |
| the **number** of each version | the entry, `tsqlById[id].numberByVersion` | 1, 2, 3 …, given when a version is made, **never given again**: a version removed leaves a gap (`numberNext`) |
| its **head** | the item (`versionIdHead`), mirrored in the entry (`versionHead`) | the version that is current: the text a save starts from |
| its **name, description, group, rank** | the entry, `tsqlById` | none: said of the text as a whole. Renamed by its path (`/sql2fetchxml/tsql/{id}`) |
| the **groups** | the entry, `groupById` with `target: tsql` | the texts are a place of the trees beside the conversions ([The tree of a conversion](s2f_impl_query.md#the-tree-of-a-conversion)): put in order by rank, a group holds texts only |
| who is **bound** to a version | the query, `queryById[id].source = { tsql, version }` | the binding is said by the query alone; a version knows its users by looking ([`binding_list`](#reading)) |

A version is named by its id everywhere a program reads it, and by `v{number}` where a person does: the path of a version is `/sql2fetchxml/tsql/{id}/v{number}`, and `tsql/get`, `head/set` and `version/remove` take either.

## The rules

All are kept by the backend, which refuses what breaks one with the reason; the app only shows them.

| | rule |
| --- | --- |
| **saving** | the text of the head is **saved in place** (`tsql/save`) while no query is bound to it: the same version, its text, hash and time changed, as the asset layer rewrites an item in place (`updateInPlace`). Once a query is bound to the head, **the head is frozen**: a save is a **new version** (`isNewVersion`), the next number, the head from then on. A new version can always be asked for |
| **a version** | is **removed** only when **no query is bound to it**; by the asset layer, never the head and never the only one |
| **a text** | is **removed** only when **no query is bound to any of its versions** |
| **a bound query** | **has no text of its own to change**: `query/update { sql }` is refused while it is bound. It is let go first (`source: null`), or the T-SQL text is saved as a new version and the query bound to that one |
| **the head moved** | `tsql/head/set` makes an older version current again: the next save starts from it (in place when nothing is bound to it, else as a new version) |

Saving the same text again changes nothing (`saved: unchanged`).

## Taking a text

A query is bound by `query/create { source }` or `query/update { source: { tsql, version } }`: the version must be there. Its own text follows the version it is bound to (a new version of the query's own item, when it differs), so that **letting it go keeps what is seen**: `query/update { source: null }` leaves the text as it was, now the query's own, a version of it noted *taken from the T-SQL text …, version n* (unless the same update gives a text of its own).

`query/get` answers, of a bound query, the text of the version (`isFrozen: true`) and what is said of its source: `{ tsql, version, number, name, path, versionPath, isHead, headNumber }`, so the app says whether a later version exists. A version asked for by its own id (`query/get { version }`) is a version of the query's own text, never of the T-SQL text.

`tsql/from-query { query }` keeps the text of a query as a new T-SQL text (version 1) and binds the query to it, at once.

A playground takes a version the same way, in the browser of the app only ([The tool](s2f_impl_ui.md#the-text-and-where-it-comes-from)); saved as a query, the query is bound to it.

## Reading

| | |
| --- | --- |
| `tsql_list()` | the texts in the order of their tree: `{ id, name, description, group, rank, versionCount, versionHead, headNumber, useCount, path }` |
| `tsql_get(id, version?)` | a text with the text of its head (or of a version), `isFrozen` of that version, and `versionList`: each version, the latest first, with `number`, `isHead`, `path`, `useList` (the queries bound to it: `{ query, name, target, path }`), `isFrozen` |
| `binding_list()` | every query bound: `{ query, name, target, path, tsql, version }` |

## As resources

```text
/sql2fetchxml/tsql                    the T-SQL texts: a kind of the tool (hasTree)
/sql2fetchxml/group/{id}              a group of texts (target tsql), under it (isTree)
/sql2fetchxml/tsql/{id}               a text, under its group or under the kind (isTree)
/sql2fetchxml/tsql/{id}/v{number}     a version of it (isTree); a query bound to it uses it: an edge "text from"
```

The versions are things of the tree of the texts (a text is a folder of its versions in the side panel), and the ends of the uses the side panel and the landing page draw ([The tool](s2f_impl_ui.md#the-landing-page)).

## The apis

| api | |
| --- | --- |
| `sql2fetchxml/tsql/list` | the texts |
| `sql2fetchxml/tsql/get { id, version? }` | a text: of its head, or of `version` (its id or `v{number}`) |
| `sql2fetchxml/tsql/create { sql?, name?, description?, group? }` | made at once: without a text the first example of a program, without a name the next free one (*T-SQL 1*) |
| `sql2fetchxml/tsql/update { id, name?, description?, group? }` | what is said of it; its text is saved with `tsql/save` |
| `sql2fetchxml/tsql/save { id, sql, isNewVersion?, note? }` | in place, or as a new version (the only way once the head is frozen): answers the text with `saved` (`in-place`, `version`, `unchanged`) |
| `sql2fetchxml/tsql/head/set { id, version }`, `…/version/remove { id, version }` | the head moved; a version removed (only one no query is bound to) |
| `sql2fetchxml/tsql/remove { id }` | only when no query is bound to any of its versions |
| `sql2fetchxml/tsql/from-query { query, name? }` | the text of a query kept as a T-SQL text, the query bound to its version 1 |

The tests: `tests/test_sql2fetchxml_tsql.py`.
