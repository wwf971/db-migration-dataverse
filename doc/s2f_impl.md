<!-- sql2fetchxml (s2f): a SELECT statement written as a FetchXML query, T-SQL beyond one query written as a C# program (tsql2csharp) or a JavaScript program (tsql2javascript), the queries a person keeps, the T-SQL texts they take their text from, the runtimes, the tool of the app. The root of the documents s2f_impl_{part}.md. Parent document: dmt_impl.md -->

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

**A text is written as one of three things**, its target:

| target | for | what is answered |
| --- | --- | --- |
| `fetchxml` | a SELECT statement that one FetchXML query can say | that query |
| `csharp` (**tsql2csharp**) | T-SQL beyond one query: a batch (variables, a text run by `EXEC`), computed columns, a pivot, the join of another query's rows | a C# program running the FetchXML queries it needs through the SDK for .NET and computing the rest, to be scheduled as a batch |
| `javascript` (**tsql2javascript**) | the same T-SQL | a JavaScript program of Node.js doing the same through the Web API |

The programs start where the query stops: what the translation refuses as *valid SQL that FetchXML cannot say* is what a program computes after reading. All three read the statement with the same parser and write a join or a test into FetchXML the same way; the two programs are one plan written in two languages.

**A text is written in the query, or taken from a T-SQL text** kept on its own, with versions: a query bound to a version reads it, frozen ([s2f_impl_tsql.md](s2f_impl_tsql.md)). **What each target runs on is said by a runtime**, with the versions of what it is made of ([Runtimes](#runtimes)).

| part | where | what it does | document |
| --- | --- | --- | --- |
| the translation | `dmt/sql2fetchxml/sql_parse.py`, `sql_translate.py` | SQL text in, FetchXML and the problems of the translation out | [s2f_impl_translate.md](s2f_impl_translate.md) |
| tsql2csharp | `dmt/sql2fetchxml/tsql2csharp.py`, `tsql_batch.py`, `tsql_plan.py`, `tsql_csharp.py`, `tsql_function.py`, `csharp/` | T-SQL in; the plan (FetchXML reads and steps), the files of a C# program and the problems of the conversion out | [s2f_impl_tsql2csharp.md](s2f_impl_tsql2csharp.md) |
| tsql2javascript | `dmt/sql2fetchxml/tsql2javascript.py`, `tsql_javascript.py`, `javascript/` | the same plan written as the files of a JavaScript program | [s2f_impl_tsql2javascript.md](s2f_impl_tsql2javascript.md) |
| the queries kept | `dmt/sql2fetchxml/query_store.py` | queries with name, description, metadata, group, the versions of their text or the version of a T-SQL text they are bound to | [s2f_impl_query.md](s2f_impl_query.md) |
| the T-SQL texts | `dmt/sql2fetchxml/tsql_store.py` | texts with versions numbered once, saved in place or as a new version, removed only when nothing is bound | [s2f_impl_tsql.md](s2f_impl_tsql.md) |
| the runtimes | `dmt/sql2fetchxml/runtime.py` | what each conversion runs on, with the versions | [below](#runtimes) |
| the graph | `dmt/sql2fetchxml/resource_graph.py` | everything of the tool as resources and uses | [As resources](s2f_impl_query.md#as-resources) |
| the apis | `dmt/api/api_sql2fetchxml.py` | `sql2fetchxml/*` | [below](#the-apis) |
| the Rust version | `rust-sql2fetchxml/src/` (`parse.rs`, `translate.rs`, `batch.rs`, `plan/`, `convert.rs`, `csharp.rs`, `javascript.rs`, `store.rs`, `graph.rs`) | the same translation, conversions, queries kept, T-SQL texts and graph, answer for answer and file for file (doc/dmt_impl_rust.md#status) | [dmt_impl_rust.md](dmt_impl_rust.md) |
| the tool | `app/frontend/src/view/Sql2FetchXml.jsx`, `Sql2FetchXmlTsql.jsx`, `Sql2FetchXmlOverview.jsx`, `Sql2FetchXmlDialog.jsx`, `Tsql2Csharp.jsx`, `sql2fetchxml-store.js` | the landing page, the text and what it is written as side by side, the queries, the T-SQL texts, the runtimes | [s2f_impl_ui.md](s2f_impl_ui.md) |

**Where it comes from.** XrmToolBox's plugin SQL 4 CDS does this inside a much larger engine: it translates what FetchXML can say and computes the rest in memory on the PC (`0-report-xrmtoolbox.md` §4.1). This layer is written for the tool, in python, from the public description of FetchXML (Microsoft Learn) and of SQL, and from how SQL 4 CDS is documented to behave; none of its code is used. The translation keeps to the part that needs no engine: **what FetchXML itself can say**. The rest is refused with the reason, and said to be valid SQL that FetchXML cannot say ([Problems](s2f_impl_translate.md#problems)), since a translation has nothing to compute the rest with. tsql2csharp is the other half, as source rather than as an engine: the reads and the steps SQL 4 CDS would plan and run on the PC are written out once as a program.

It is not the **TDS endpoint**, which the tool lists among its API systems ([API systems](dmt_impl_connection.md#api-systems)): that is real SQL sent to an online database and run there. Here SQL never reaches a database.

## Runtimes

**Every conversion says what it runs on**: the language it is written in, what runs it, the API of Dataverse it reads through, and the versions of each, as the files written for it ask for them (`dmt/sql2fetchxml/runtime.py`, `RUNTIME_LIST`; the versions of the packages are read from `tsql_csharp.SDK` and `tsql_javascript.RUNTIME`, so a template asking for another is said with no other change). A runtime is a built-in resource of the tool (`/sql2fetchxml/runtime/{id}`), and each query kept uses the one of its target and options (an edge *runs on*):

| runtime | conversion | made of |
| --- | --- | --- |
| `fetchxml` | SQL to FetchXML | FetchXML, run by whoever sends it: the Web API v9.2 (`GET {table set}?fetchXml=`) or the SDK for .NET (`RetrieveMultiple` of a `FetchExpression`) |
| `csharp-dataverse-client` | T-SQL to C#, `sdk: dataverse-client` | C# 7.3 · .NET 8 (`net8.0`) · the SDK for .NET, `Microsoft.PowerPlatform.Dataverse.Client` 1.* (`ServiceClient`): online |
| `csharp-xrm-tooling` | T-SQL to C#, `sdk: xrm-tooling` | C# 7.3 · .NET Framework 4.8 (`net48`) · `Microsoft.CrmSdk.XrmTooling.CoreAssembly` 9.1.* (`CrmServiceClient`): on-premises and online |
| `javascript-node-webapi` | T-SQL to JavaScript, `runtime: node-webapi` | JavaScript (ES2022 modules) · Node.js 18 or later · the Web API v9.2 with `fetch` · OAuth 2.0 client credentials; no package of npm |

`runtime_of(target, option)` names the runtime of a conversion; the answers of `query/list` and `query/get` hold it (`runtime`).

## Examples

The tool ships its own examples (`dmt/sql2fetchxml/example/`: a list, `example.yaml`, and a `.sql` file each), per target (a program in JavaScript takes those of a program in C#: the same T-SQL): SELECT statements one FetchXML query says, and T-SQL a program says, from one statement to a batch built as text and run by `EXEC` with a pivot, `StringMap` and a report's pre-filter, one joining a table once per number of a question, with `ROW_NUMBER` and `PIVOT`, a report script whose tests are added by `IF` from the values its screen gives, with `STRING_SPLIT`, and a statement with queries inside its conditions (`NOT EXISTS`, `IN`). **Every name in them is invented** (the course catalogue of a training company): none is of a real system, whatever a person's own scripts look like. The first example of a target is the text a new query of it starts with; any text can be filled with any of them ([The pages](s2f_impl_ui.md#the-pages)). The tests convert every example, and compile and run the programs of the survey, of the answers by question, of the enrollments by topic and of the courses with their latest picture ([Checking a program](s2f_impl_tsql2csharp.md#checking-a-program)).

## The apis

| api | |
| --- | --- |
| `sql2fetchxml/translate { sql, database? }` | the translation: `{ isOk, isSqlValid, fetchXml, problemList, table, isAggregate }` ([s2f_impl_translate.md](s2f_impl_translate.md)). It needs no workspace unless `database` is given |
| `sql2fetchxml/tsql2csharp/convert { sql, name?, option?, database? }` | the conversion: `{ isConverted, isSqlValid, name, problemList, statement, plan, fileList }` ([s2f_impl_tsql2csharp.md](s2f_impl_tsql2csharp.md)). It needs no workspace unless `database` is given |
| `sql2fetchxml/tsql2csharp/export { sql, dir, name?, option?, database? }` | the program written as the folder `{dir}/{Name}`: files of the same names are replaced, nothing else is touched |
| `sql2fetchxml/tsql2csharp/zip { ... }` | the folder as a zip (base64) |
| `sql2fetchxml/tsql2javascript/convert`, `…/export`, `…/zip` | the same, as a JavaScript program ([s2f_impl_tsql2javascript.md](s2f_impl_tsql2javascript.md)); `option.runtime` in place of `option.sdk` |
| `sql2fetchxml/runtime/list` | the runtimes, each with what it is made of and the versions ([Runtimes](#runtimes)) |
| `sql2fetchxml/example/list { target? }` | the examples a text can be filled with ([Examples](#examples)) |
| `sql2fetchxml/graph` | the queries, the T-SQL texts with their versions, the groups and the runtimes as a graph (`nodeList`, `edgeList`: [As resources](s2f_impl_query.md#as-resources)) |
| `sql2fetchxml/query/list` | `{ queryList, groupList, tsqlList }` |
| `sql2fetchxml/query/get { id, version? }` | a query with its text (of the head, or of a version) and its versions |
| `sql2fetchxml/query/create { sql?, name?, description?, metadata?, group?, database?, target?, csharpOption?, javascriptOption?, source? }` | a query kept. Without a text it starts with the first example of its target, without a name it has the next free one: a query is made at once ([The pages](s2f_impl_ui.md#the-pages)). `source: { tsql, version }`: bound to that version of a T-SQL text |
| `sql2fetchxml/query/update { id, sql?, note?, name?, description?, metadata?, group?, database?, target?, csharpOption?, javascriptOption?, source? }` | only what is given; `sql` is a new version when it differs from the head, refused while the query is bound; `source: null` lets it go, the text of the version becoming its own ([s2f_impl_tsql.md](s2f_impl_tsql.md#taking-a-text)) |
| `sql2fetchxml/query/remove { id }` | |
| `sql2fetchxml/query/version/list`, `…/head/set { id, version }`, `…/version/remove { id, version }` | the versions of the text |
| `sql2fetchxml/group/create { name?, description?, target? }`, `…/update`, `…/remove` | groups, each of one place: a conversion, or the T-SQL texts (`target: tsql`) |
| `sql2fetchxml/tree/move { key, parent?, before?, after? }` | a query, a T-SQL text or a group put at a place of its tree ([The tree of a conversion](s2f_impl_query.md#the-tree-of-a-conversion)) |
| `sql2fetchxml/tsql/*` | the T-SQL texts: `list`, `get`, `create`, `update`, `save`, `head/set`, `version/remove`, `remove`, `from-query` ([s2f_impl_tsql.md](s2f_impl_tsql.md#the-apis)) |

On the command line: `dmt sql translate [file | -] [--database ID]` (FetchXML on the output, the problems on the error output, exit 1 when it could not be translated), `dmt sql tsql2csharp [file | -] [--name NAME] [--out DIR] [--sdk SDK] [--database ID]` (the steps on the output; with `--out` the program written as a folder there), `dmt sql list`, `dmt sql show ID`.
