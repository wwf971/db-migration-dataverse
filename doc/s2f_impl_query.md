<!-- sql2fetchxml: the SQL queries a person keeps: a frontend object whose items are the texts, with versions; groups; the queries as resources. Parent document: s2f_impl.md -->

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
```

| what | where it is | versions |
| --- | --- | --- |
| the **text** of a query | the data item: a `.sql` file per version | every saved change is a version, with an optional note. The head is the text of the query |
| its **name, description, metadata, group**, the database its names are looked up in | the metadata of the entry (`queryById`) | none: they say something of the query as a whole |
| the **groups**: a name and a description each | the metadata of the entry (`groupById`) | none |

- **Metadata** is any JSON object: a ticket, an owner, tags. The app types it as names with values, or as JSON.
- **A query is in one group or in none.** A group holds no files: it is a line of the entry that queries name, so moving a query changes nothing on disk but that line, and a group removed leaves its queries, in no group.
- **Versions follow the rules of the asset layer**, as the data items of a database do: the head can be moved to an older version (a later save is then made from it), and a version can be removed, never the head and never the only one.
- A query and a group are **renamed by their path**, like every resource ([Renaming](dmt_impl_project.md#renaming)).

## As resources

The queries and groups are a graph of their own root, in the form of the graph of the project ([The resources as a graph](dmt_impl_project.md#the-resources-as-a-graph)), so the path bar and the side panel of the app draw them as they draw any resource:

```text
/sql2fetchxml                 the tool: a statement written, with nothing kept
/sql2fetchxml/query           the queries kept
/sql2fetchxml/group/{id}      a group: it stands under the queries and holds its own
/sql2fetchxml/query/{id}      a query: under its group, or under the queries when in none
```

The path of a query never changes when it moves to another group: only what holds it does.
