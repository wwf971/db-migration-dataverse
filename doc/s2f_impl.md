<!-- sql2fetchxml (s2f): a SELECT statement written as a FetchXML query, T-SQL beyond one query written as a C# program (tsql2csharp), the queries a person keeps, the tool of the app. The root of the documents s2f_impl_{part}.md. Parent document: dmt_impl.md -->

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

**A text is written as one of two things**, its target:

| target | for | what is answered |
| --- | --- | --- |
| `fetchxml` | a SELECT statement that one FetchXML query can say | that query |
| `csharp` (**tsql2csharp**) | T-SQL beyond one query: a batch (variables, a text run by `EXEC`), computed columns, a pivot, the join of another query's rows | a C# program running the FetchXML queries it needs and computing the rest, to be scheduled as a batch |

The second starts where the first stops: what the translation refuses as *valid SQL that FetchXML cannot say* is what a program computes after reading. Both read the statement with the same parser and write a join or a test into FetchXML the same way.

| part | where | what it does | document |
| --- | --- | --- | --- |
| the translation | `dmt/sql2fetchxml/sql_parse.py`, `sql_translate.py` | SQL text in, FetchXML and the problems of the translation out | [s2f_impl_translate.md](s2f_impl_translate.md) |
| tsql2csharp | `dmt/sql2fetchxml/tsql2csharp.py`, `tsql_batch.py`, `tsql_plan.py`, `tsql_csharp.py`, `tsql_function.py`, `csharp/` | T-SQL in; the plan (FetchXML reads and steps), the files of a C# program and the problems of the conversion out | [s2f_impl_tsql2csharp.md](s2f_impl_tsql2csharp.md) |
| the queries kept | `dmt/sql2fetchxml/query_store.py` | queries with name, description, metadata, group, and the versions of their text | [s2f_impl_query.md](s2f_impl_query.md) |
| the apis | `dmt/api/api_sql2fetchxml.py` | `sql2fetchxml/*` | [below](#the-apis) |
| the tool | `app/frontend/src/view/Sql2FetchXml.jsx`, `Sql2FetchXmlDialog.jsx`, `Tsql2Csharp.jsx`, `sql2fetchxml-store.js` | the text and what it is written as side by side, the queries and groups | [s2f_impl_ui.md](s2f_impl_ui.md) |

**Where it comes from.** XrmToolBox's plugin SQL 4 CDS does this inside a much larger engine: it translates what FetchXML can say and computes the rest in memory on the PC (`0-report-xrmtoolbox.md` §4.1). This layer is written for the tool, in python, from the public description of FetchXML (Microsoft Learn) and of SQL, and from how SQL 4 CDS is documented to behave; none of its code is used. The translation keeps to the part that needs no engine: **what FetchXML itself can say**. The rest is refused with the reason, and said to be valid SQL that FetchXML cannot say ([Problems](s2f_impl_translate.md#problems)), since a translation has nothing to compute the rest with. tsql2csharp is the other half, as source rather than as an engine: the reads and the steps SQL 4 CDS would plan and run on the PC are written out once as a program.

It is not the **TDS endpoint**, which the tool lists among its API systems ([API systems](dmt_impl_connection.md#api-systems)): that is real SQL sent to an online database and run there. Here SQL never reaches a database.

## Examples

The tool ships its own examples (`dmt/sql2fetchxml/example/`: a list, `example.yaml`, and a `.sql` file each), per target: SELECT statements one FetchXML query says, and T-SQL a program says, from one statement to a batch built as text and run by `EXEC` with a pivot, `StringMap` and a report's pre-filter, one joining a table once per number of a question, with `ROW_NUMBER` and `PIVOT`, a report script whose tests are added by `IF` from the values its screen gives, with `STRING_SPLIT`, and a statement with queries inside its conditions (`NOT EXISTS`, `IN`). **Every name in them is invented** (the course catalogue of a training company): none is of a real system, whatever a person's own scripts look like. The first example of a target is the text a new query of it starts with; any text can be filled with any of them ([The pages](s2f_impl_ui.md#the-pages)). The tests convert every example, and compile and run the programs of the survey, of the answers by question, of the enrollments by topic and of the courses with their latest picture ([Checking a program](s2f_impl_tsql2csharp.md#checking-a-program)).

## The apis

| api | |
| --- | --- |
| `sql2fetchxml/translate { sql, database? }` | the translation: `{ isOk, isSqlValid, fetchXml, problemList, table, isAggregate }` ([s2f_impl_translate.md](s2f_impl_translate.md)). It needs no workspace unless `database` is given |
| `sql2fetchxml/tsql2csharp/convert { sql, name?, option?, database? }` | the conversion: `{ isConverted, isSqlValid, name, problemList, statement, plan, fileList }` ([s2f_impl_tsql2csharp.md](s2f_impl_tsql2csharp.md)). It needs no workspace unless `database` is given |
| `sql2fetchxml/tsql2csharp/export { sql, dir, name?, option?, database? }` | the program written as the folder `{dir}/{Name}`: files of the same names are replaced, nothing else is touched |
| `sql2fetchxml/tsql2csharp/zip { ... }` | the folder as a zip (base64) |
| `sql2fetchxml/example/list { target? }` | the examples a text can be filled with ([Examples](#examples)) |
| `sql2fetchxml/graph` | the queries and groups as a graph (`nodeList`, `edgeList`: [As resources](s2f_impl_query.md#as-resources)) |
| `sql2fetchxml/query/list` | `{ queryList, groupList }` |
| `sql2fetchxml/query/get { id, version? }` | a query with its text (of the head, or of a version) and its versions |
| `sql2fetchxml/query/create { sql?, name?, description?, metadata?, group?, database?, target?, csharpOption? }` | a query kept. Without a text it starts with the first example of its target, without a name it has the next free one: a query is made at once ([The pages](s2f_impl_ui.md#the-pages)) |
| `sql2fetchxml/query/update { id, sql?, note?, name?, description?, metadata?, group?, database?, target?, csharpOption? }` | only what is given; `sql` is a new version when it differs from the head |
| `sql2fetchxml/query/remove { id }` | |
| `sql2fetchxml/query/version/list`, `…/head/set { id, version }`, `…/version/remove { id, version }` | the versions of the text |
| `sql2fetchxml/group/create { name?, description?, target? }`, `…/update`, `…/remove` | groups, each of one conversion |
| `sql2fetchxml/tree/move { key, parent?, before?, after? }` | a query or a group put at a place of the tree of its conversion ([The tree of a conversion](s2f_impl_query.md#the-tree-of-a-conversion)) |

On the command line: `dmt sql translate [file | -] [--database ID]` (FetchXML on the output, the problems on the error output, exit 1 when it could not be translated), `dmt sql tsql2csharp [file | -] [--name NAME] [--out DIR] [--sdk SDK] [--database ID]` (the steps on the output; with `--out` the program written as a folder there), `dmt sql list`, `dmt sql show ID`.
