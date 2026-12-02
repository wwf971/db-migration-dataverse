<!-- sql2fetchxml: the SQL queries a person keeps: a frontend object whose items are the texts, with versions, or bound to a version of a T-SQL text; groups; the trees; the queries as resources. Parent document: s2f_impl.md -->

# sql2fetchxml, the Queries Kept: Design

`dmt/sql2fetchxml/query_store.py` (`QueryStore`).

A query a person keeps is **a data item of a frontend object** of the doc page of the workspace (react-doc `main/doc_page_impl_obj_frontend.md`), as everything read from a database is ([Objects the tool writes itself](dmt_impl_doc_page.md#objects-the-tool-writes-itself)): the tool writes the files of the asset layer itself, so it needs no react-doc, and the doc page shows the object like any other.

```text
{workspace}/dmt-project.yaml          sql2fetchxml: { object: frontend:{id} }     made by the first query kept
{workspace}/doc/.doc-page/object-frontend/{id}--SQL queries/      type db-migration.sql2fetchxml
  item/{entry}/                       the entry: what is said of each query, and the groups
  item/main/item-list.yaml            one record per query: key query.{id}, kind sql-query, its name
  item/main/query/{itemId}/
    item.yaml                         the versions of the text, which one is the head
    {versionId}.sql                   the text of a version: the SQL itself
  item/main/tsql/{itemId}/            a T-SQL text kept on its own, its versions likewise (s2f_impl_tsql.md)
```

| what | where it is | versions |
| --- | --- | --- |
| the **text** of a query | the data item: a `.sql` file per version | every saved change is a version, with an optional note. The head is the text of the query |
| its **name, description, metadata, group**, the database its names are looked up in, **what it is written as** (`target`: `fetchxml`, `csharp` or `javascript`, with the options of each program, `csharpOption`, `javascriptOption`: [s2f_impl_tsql2csharp.md](s2f_impl_tsql2csharp.md#options), [s2f_impl_tsql2javascript.md](s2f_impl_tsql2javascript.md#options)) | the metadata of the entry (`queryById`) | none: they say something of the query as a whole |
| **where its text comes from** (`source`): none, its own text; or `{ tsql, version }`, a version of a T-SQL text it is bound to, whose text it reads, frozen | the metadata of the entry (`queryById`) | none ([s2f_impl_tsql.md](s2f_impl_tsql.md#taking-a-text)) |
| the **groups**: a name and a description each, the place it is of (`target`: a conversion, or `tsql` for the T-SQL texts), its rank | the metadata of the entry (`groupById`) | none |
| the **rank** of a query and of a group: where it stands among the things at its place | the metadata of the entry, with the rest of what is said of it | none |

- **Metadata** is any JSON object: a ticket, an owner, tags. The app types it as names with values, or as JSON.
- **A query is made at once**, with the next free name and, without a text, the first example of its target ([Examples](s2f_impl.md#examples)); it is named and placed afterwards, on its page.
- **A query is written as a FetchXML query, a C# program or a JavaScript program.** The text is the same data item either way: only the line of the entry differs, and the program is called by the name of the query. Only the options that differ from the defaults are kept, those of each program apart.
- **A query bound to a version of a T-SQL text has no text of its own to change**: its own item follows the version it is bound to, so letting it go leaves what is seen ([s2f_impl_tsql.md](s2f_impl_tsql.md#taking-a-text)). The versions of its own text stay, and are read as before.
- **A query is in one group or in none.** A group holds no files: it is a line of the entry that queries name, so moving a query changes nothing on disk but that line, and a group removed leaves its queries, in no group.
- **A group is of one conversion**, and holds queries written as it. A query written as something else (the switch *Written as* on its page) leaves its group and is the last of the other conversion. A group made before groups said what they are of is of the conversion of its first query.
- **Versions follow the rules of the asset layer**, as the data items of a database do: the head can be moved to an older version (a later save is then made from it), and a version can be removed, never the head and never the only one.
- A query and a group are **renamed by their path**, like every resource ([Renaming](dmt_impl_project.md#renaming)).

## The tree of a conversion

The queries and the groups of a conversion are **a tree a person puts in order**: at the top the groups and the queries in no group, in a group its queries. The T-SQL texts are a tree the same way, a place of their own (`tsql`) beside the conversions: their groups hold texts only, a text in a tree is `tsql:{id}`, and its versions stand under it (in the order of their numbers, not put in order by anyone). What stands at one place is ordered by **the rank of each** (`dmt/util/rank.py`), a text of the digits `0-9a-z` compared as texts are:

```text
rank_between(low, high)     a rank after low and before high ('': no bound)      'i' < 'r' < 'ri'
```

Between two ranks there is always another, a digit longer when they stand next to each other, so **moving one thing changes one line of the entry** and nothing else is ever renumbered. A thing made is the last of its place. A thing given no rank yet (made before there were ranks) stands after those that have one, in the order it was made, and is given its rank the first time something is moved at its place.

`sql2fetchxml/tree/move { key, parent?, before?, after? }` puts a thing (`key`: `query:{id}`, `tsql:{id}`, `group:{id}`) at a place: in a group (`parent: group:{id}`, of a query) or among the groups and the queries in no group (none), right before another (`before`), right after one (`after`), or the last there (neither). A group stands among the groups of its place only; a query stands in a group of its conversion, a T-SQL text in a group of the texts. The app sends it when a row of the tree is dropped ([s2f_impl_ui.md](s2f_impl_ui.md#the-tree-of-a-conversion)), and when a row of a list of a page is (below).

**Every flat list of a place stands as its tree reads top to bottom**: the groups and the things in no group by rank, the things of a group where the group stands (`query_list`, `tsql_list`; `_tree_index` of `query_store.py`), so a row dragged in a list of a page is put where the tree shows it. There a row is put among its own siblings only (`rowMove` of `sql2fetchxml-store.js`): a row of a group beside another of its group; a row in no group beside another in no group, or right before or right after a group at whose edge it is dropped; dropped among the rows of another group it moves nothing, and a notice says to put it into another group in the tree. The groups of a conversion, listed alone, are put among one another.

## As resources

Everything of the tool is a graph of its own root, in the form of the graph of the project ([The resources as a graph](dmt_impl_project.md#the-resources-as-a-graph); `dmt/sql2fetchxml/resource_graph.py`), so the path bar of the app draws it as it draws any resource, the side panel as trees, and the landing page as blocks joined by their uses ([s2f_impl_ui.md](s2f_impl_ui.md#the-landing-page)):

```text
/sql2fetchxml                         the tool: its landing page
/sql2fetchxml/playground              the overview of the playgrounds: holds none, points at each (an edge)
/sql2fetchxml/tsql                    the T-SQL texts (hasTree)
/sql2fetchxml/tsql/{id}               a text: under its group, or under the T-SQL texts (isTree)
/sql2fetchxml/tsql/{id}/v{number}     a version of it (isTree)
/sql2fetchxml/{target}                a conversion: fetchxml, csharp, javascript (hasTree)
/sql2fetchxml/{target}/playground     its playground, first under it: a text written with nothing kept
/sql2fetchxml/group/{id}              a group: under the conversion or the T-SQL texts it is of (isTree)
/sql2fetchxml/query/{id}              a query: under its group, or under the conversion it is written as (isTree)
/sql2fetchxml/runtime                 the runtimes (s2f_impl.md#runtimes)
/sql2fetchxml/runtime/{id}            one of them, built in
```

| use | from | to |
| --- | --- | --- |
| *text from* | a query bound to a version | that version |
| *runs on* | a query | the runtime of its target and options |
| *names from* | a query | the database its names are looked up in |
| *lists it* | the overview of the playgrounds | each playground |

The nodes of a place stand in the order of its tree. The path of a query never changes when it moves to another group, is written as something else or is bound: only what holds it, and what it uses, does.
