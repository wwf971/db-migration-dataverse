<!-- sql2fetchxml, tsql2javascript: T-SQL written as a JavaScript program of Node.js reading Dataverse through the Web API: the same plan as tsql2csharp, another writer; the values of JavaScript; the Web API; checking a program on a stand-in. Parent document: s2f_impl.md -->

# sql2fetchxml, T-SQL to JavaScript (tsql2javascript): Design

The third target of a text, beside the FetchXML query and the C# program ([s2f_impl.md](s2f_impl.md)): **the same T-SQL written as a JavaScript program** that runs as a batch on Node.js and reads Dataverse through its **Web API**, where the C# program reads it through the SDK for .NET.

```text
T-SQL ──▶ the batch ──▶ the statement ──▶ the plan ──┬──▶ tsql_csharp.py       a C# program (SDK for .NET)
          tsql_batch     sql_parse_wide    tsql_plan  └──▶ tsql_javascript.py   a JavaScript program (Web API)
```

**Only the writer differs.** `tsql2javascript(sql, name, option, lookup)` (`dmt/sql2fetchxml/tsql2javascript.py`) runs the pipeline of tsql2csharp (`tsql2csharp.program_convert`) with its own writer, so a text is converted, refused, guessed and noted the same way, at the same places, whatever language it is written in; everything [s2f_impl_tsql2csharp.md](s2f_impl_tsql2csharp.md) says of the batch and the plan holds here. It answers `{ isConverted, isSqlValid, name, problemList, statement, plan, fileList }`; in the plan, a step stands in `batch.js` (`file`, `fileLine`, `method`: `step03Read`) and a read in `query/NN-table.fetchxml`.

## Where it runs

The program is written for one place, its **runtime** (the option `runtime`, [Runtimes](s2f_impl.md#runtimes)):

| runtime | | |
| --- | --- | --- |
| `node-webapi` | Node.js 18 or later (`fetch` built in), ES modules | the Dataverse Web API v9.2: OData 4.0, FetchXML as `GET {table set}?fetchXml=…`, `$batch` for a query too long for an address, `EntityDefinitions` for the types of the columns; an application user signing in with a client secret (OAuth 2.0 client credentials of Microsoft Entra ID), or a token got elsewhere |

It needs no package of npm. `batch.js`, `runtime/sql.js` and `runtime/rows.js` need nothing of Node.js; `main.js`, `settings.js`, `query.js` and `csv.js` read the command line and the files, and `dataverse.js` needs `fetch`. Another place (a page of a model-driven app reading through `Xrm.WebApi`, a function in the cloud) is another runtime: another `dataverse.js` and another start, with the same `batch.js`.

## The program

`javascript_file_list` writes the plan as a folder (`dmt/sql2fetchxml/tsql_javascript.py`, templates in `dmt/sql2fetchxml/javascript/`):

```text
{Name}/
  package.json               type module, engines node >= 18, no dependency
  main.js                    connect, run the steps, write the CSV file; ends with 0, or 1 when anything failed
  batch.js                   the plan: run calls one function per step, in order; each holds its T-SQL as a comment
  query/01-table.fetchxml    the reads, as files the program reads beside itself
  runtime/sql.js             what T-SQL means: NULL, comparison, Decimal and Guid, one function per function of T-SQL
  runtime/rows.js            a row; join, group, sort, number, split, exists
  runtime/dataverse.js       a FetchXML query through the Web API, every page, as rows; the connection
  runtime/query.js, csv.js, settings.js
  batch.settings, README.md, plan.json, source/original.sql, source/statement.sql
```

`batch.js` says what `Batch.cs` says, line for line, in the words of JavaScript: an expression is written with the functions of `Sql` (the name of the method of `Sql.cs` with its first letter small: `Sql.dateAdd`, `Sql.cast("varchar(10)", x, 120)`), a row is a `Row` (`r.get("alias.column")`, `Row.of({ … })`), a read is `await service.read(query("01-r.fetchxml"), "r", parameter, true)`. A function of T-SQL added to `tsql_function.py` is a method of `csharp/Sql.cs` **and** a function of `javascript/runtime/sql.js`. The names of the rows of the steps avoid the words of JavaScript too (`JS_WORD` of `tsql_plan.py`, beside `CSHARP_WORD`).

### The values

The Web API answers JSON, which has one kind of number and no date: the program **reads the type of every column of the tables it reads from their metadata** (`EntityDefinitions(LogicalName='…')?$expand=Attributes($select=LogicalName,AttributeType)`, once per table, when it is first read) and makes each value what SQL Server held:

| type of the column | value |
| --- | --- |
| `Integer`, `BigInt`, `Picklist`, `State`, `Status` | a number with no fraction: a whole number (7 / 2 is 3, as in SQL) |
| `Decimal`, `Money`; a number written with a point in the T-SQL | a `Decimal` of `sql.js`: exact, with its scale (sums of money do not drift), divided as .NET divides decimals |
| `Double` | a number (one holding a whole value is taken as whole) |
| `DateTime` | a `Date` whose UTC fields are the date and time as the database holds them (in UTC); `GETDATE()` the time of its zone the same way |
| `Uniqueidentifier`, `Lookup`, `Customer`, `Owner` | a `Guid` (written in capitals, as SQL Server writes it) |
| `Boolean` | true or false |

A label is the formatted value the Web API answers beside a value (`…@OData.Community.Display.V1.FormattedValue`), as `alias.column@label`. A lookup of the first table comes as `_column_value`, a column of a linked table as `alias.column`.

### Reading

A read sends its FetchXML with `count` and `page` set on `<fetch>`, and follows `@Microsoft.Dynamics.CRM.morerecords`; the paging cookie of the answer (`@Microsoft.Dynamics.CRM.fetchxmlpagingcookie`, its `pagingcookie` encoded twice) is put back as `paging-cookie`, unless the read is paged by number alone ([What a read says itself](s2f_impl_tsql2csharp.md#what-a-read-says-itself)). A read by key sends 500 keys a request; an address longer than 30,000 characters goes inside a `$batch`. A request throttled (429, 503) is sent again after the time the service says; a token that ran out is asked for again once.

### Settings

As for C# (command line, environment `BATCH_…`, `batch.settings`), with the words of the Web API: `Connection` is `AuthType=ClientSecret;Url=…;ClientId=…;ClientSecret=…[;TenantId=…]` (without `TenantId` the tenant is the one the environment names when it is asked without a token) or `AuthType=Token;Url=…;Token=…`; `ApiVersion` (`9.2`); `GetDateTimeZone` is an IANA name (`Asia/Tokyo`); `OutputEncoding` is `utf-8` (with its mark) or `utf-16le`, another (`shift_jis`) with the package `iconv-lite` installed beside the batch.

## Options

| option | default | |
| --- | --- | --- |
| `runtime` | `node-webapi` | where the program runs, and with what it reads Dataverse |
| `isKeyedRead`, `isLinkMany`, `linkEntityMax`, `nameColumn`, `inputList` | as for C# | the same decisions of the plan ([Options](s2f_impl_tsql2csharp.md#options)) |

A query kept written as JavaScript keeps the options that differ from these (`javascriptOption`), beside those of C# (`csharpOption`): written as one or the other, each keeps its own.

## Checking a program

`tests/test_tsql2javascript.py`, at two depths:

| | needs | what is checked |
| --- | --- | --- |
| as text | nothing (Node.js for `node --check`) | every example of a program converts; the folder holds what it should (`package.json` of type module, no dependency, a query file per read, no mark of utf-8 on a `.js`); every `.js` is read by Node.js, and every name `batch.js` imports is exported |
| run (`TestProgramRuns`) | Node.js 18 or later (`node` on the path, or `DMT_NODE`); skipped without | the program of an example, run on a **stand-in for the Web API** (`tests/tsql2javascript_harness/fake-webapi.mjs`: a `fetch` answering `EntityDefinitions` and FetchXML from rows held in memory, two a page, with the filters and link-entities of the query applied, the paging cookie encoded as Dataverse encodes it, `$batch`, a 401 without a token, a 414 for a too long address), writes **exactly the rows, the step lines and the requests the C# program writes** on the same rows (`tests/tsql2javascript_harness/{survey,question,topic,picture}/harness.mjs` are the four harnesses of C#, in JavaScript); one run sends every request inside a `$batch` |

The stand-in is not Dataverse: a program is run beside its original before it replaces it. The answers of the Web API it imitates (the names of the annotations, `_column_value`, the cookie) are those of the documentation of the Web API; nothing has run against a real Dataverse yet.
