<!-- sql2fetchxml (s2f): a SELECT statement written as a FetchXML query, the queries a person keeps, the tool of the app. The root of the documents s2f_impl_{part}.md. Parent document: dmt_impl.md -->

# sql2fetchxml: Design

**sql2fetchxml** (SQL to FetchXML; `s2f` in the names of its documents) is the part of the tool that turns SQL into FetchXML. A Dataverse database is not asked in SQL: it is asked in **FetchXML**, an XML form of a query. People think in SQL. This layer **translates a SELECT statement into the FetchXML query asking for the same rows**, and keeps the statements a person wants to keep.

```text
SELECT TOP 50 a.name, c.fullname                 <fetch top="50">
FROM account AS a                                  <entity name="account">
LEFT JOIN contact AS c                               <attribute name="name" />
  ON c.contactid = a.primarycontactid     ──▶        <filter type="and">
WHERE a.statecode = 0                                  <condition attribute="statecode" operator="eq" value="0" />
                                                     </filter>
                                                     <link-entity name="contact" from="contactid" to="primarycontactid"
                                                                  link-type="outer" alias="c">
                                                       <attribute name="fullname" />
                                                     </link-entity>
                                                   </entity>
                                                 </fetch>
```

It only translates. Nothing is sent to a database: the FetchXML is for whoever sends it (the Web API's `?fetchXml=`, FetchXML Builder, a view). It is one of [the tools of the app](dmt_impl_ui.md#the-tools), and an executable of its own, `Sql2FetchXml` ([Build targets](dmt_impl_build.md#build-targets)).

| part | where | what it does | document |
| --- | --- | --- | --- |
| the translation | `dmt/sql2fetchxml/sql_parse.py`, `sql_translate.py` | SQL text in, FetchXML and the problems of the translation out | [s2f_impl_translate.md](s2f_impl_translate.md) |
| the queries kept | `dmt/sql2fetchxml/query_store.py` | queries with name, description, metadata, group, and the versions of their text | [s2f_impl_query.md](s2f_impl_query.md) |
| the apis | `dmt/api/api_sql2fetchxml.py` | `sql2fetchxml/*` | [below](#the-apis) |
| the tool | `app/frontend/src/view/Sql2FetchXml.jsx`, `Sql2FetchXmlDialog.jsx`, `sql2fetchxml-store.js` | the two texts side by side, the queries and groups | [s2f_impl_ui.md](s2f_impl_ui.md) |

**Where it comes from.** XrmToolBox's plugin SQL 4 CDS does this inside a much larger engine: it translates what FetchXML can say and computes the rest in memory on the PC (`0-report-xrmtoolbox.md` §4.1). This layer is written for the tool, in python, from the public description of FetchXML (Microsoft Learn) and of SQL, and from how SQL 4 CDS is documented to behave; none of its code is used. It keeps to the part that needs no engine: **what FetchXML itself can say**. The rest is refused with the reason, and said to be valid SQL that FetchXML cannot say ([Problems](s2f_impl_translate.md#problems)), since a tool that only translates has nothing to compute the rest with.

It is not the **TDS endpoint**, which the tool lists among its API systems ([API systems](dmt_impl_connection.md#api-systems)): that is real SQL sent to an online database and run there. Here SQL never reaches a database.

## The apis

| api | |
| --- | --- |
| `sql2fetchxml/translate { sql, database? }` | the translation: `{ isOk, isSqlValid, fetchXml, problemList, table, isAggregate }` ([s2f_impl_translate.md](s2f_impl_translate.md)). It needs no workspace unless `database` is given |
| `sql2fetchxml/graph` | the queries and groups as a graph (`nodeList`, `edgeList`: [As resources](s2f_impl_query.md#as-resources)) |
| `sql2fetchxml/query/list` | `{ queryList, groupList }` |
| `sql2fetchxml/query/get { id, version? }` | a query with its text (of the head, or of a version) and its versions |
| `sql2fetchxml/query/create { sql, name?, description?, metadata?, group?, database? }` | a query kept |
| `sql2fetchxml/query/update { id, sql?, note?, name?, description?, metadata?, group?, database? }` | only what is given; `sql` is a new version when it differs from the head |
| `sql2fetchxml/query/remove { id }` | |
| `sql2fetchxml/query/version/list`, `…/head/set { id, version }`, `…/version/remove { id, version }` | the versions of the text |
| `sql2fetchxml/group/create`, `…/update`, `…/remove` | groups |

On the command line: `dmt sql translate [file | -] [--database ID]` (FetchXML on the output, the problems on the error output, exit 1 when it could not be translated), `dmt sql list`, `dmt sql show ID`.
