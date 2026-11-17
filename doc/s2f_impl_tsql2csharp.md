<!-- sql2fetchxml, tsql2csharp: T-SQL that ran on the SQL Server of a Dataverse database (a statement, or a batch with variables and EXEC), written as a C# program that reads Dataverse through the API and runs as a batch: the batch resolved, the plan (FetchXML reads and steps), the program, what is flagged. Parent document: s2f_impl.md -->

# sql2fetchxml, T-SQL to C# (tsql2csharp): Design

A script written for the SQL Server of an on-premises database often says more than one FetchXML query can: it computes columns, pivots rows, joins the result of another query, and is itself put together as text in variables and run by `EXEC`. The database of Dataverse online cannot be reached, so such a script cannot run there as it is. **tsql2csharp writes it as a C# program that asks Dataverse several FetchXML queries and computes the rest itself**, which is what XrmToolBox's SQL 4 CDS does on a PC each time a query runs (`1-report-t-sql-translate.md`), here written out once, as source a person can read, check and schedule as a batch.

```text
T-SQL as it ran on the database
  │ the batch       variables, texts joined, IF adding a test, EXEC
  │                                                           ->  the one SELECT it runs      tsql_batch.py
  │ the statement   read widely: WITH, a query in FROM, CASE, PIVOT, OVER, APPLY
  │                                                           ->  a tree                      sql_parse.py (sql_parse_wide)
  │ the plan        what FetchXML says itself, what is computed after reading
  │                                                           ->  reads and steps, in order   tsql_plan.py
  ▼ the program     the plan as the files of a C# project     ->  a folder                    tsql_csharp.py, csharp/
```

`tsql2csharp(sql, name, option, lookup)` (`dmt/sql2fetchxml/tsql2csharp.py`) runs the four and answers `{ isConverted, isSqlValid, name, problemList, statement, plan, fileList }`. The first three are `program_convert`, which tsql2javascript runs too with its own writer ([s2f_impl_tsql2javascript.md](s2f_impl_tsql2javascript.md)): what is said here of the batch and the plan is said of both.

**A text is never half converted, and nothing is guessed.** With one error there is no plan and no file. An error says its kind: `sql`, the text is not T-SQL as it can be read; `convert`, it is valid T-SQL that has no rule here. Either points at its place in the text **as it was given**: a problem inside the text of a variable points into that variable. A warning is a decision that needs a look (a column taken for a label); a note a decision that changes nothing a person would not expect.

## The batch

A batch is resolved before anything is converted (`batch_resolve`), since only SQL Server runs a text held in a variable:

```sql
declare @where nvarchar(max) = N' where statecode = 0'
declare @sql nvarchar(max) = N'select name from account' + @where      ->   select name from account where statecode = 0
exec(@sql)
```

| in the batch | becomes |
| --- | --- |
| `DECLARE @v type = 'text'`, `SET @v = ...`, `SET @v += ...`, texts joined by `+` | the text the variable holds, when it is the same at every run |
| `EXEC (@a + @b)`, `EXEC sp_executesql @sql, N'@p int', @p = 1` | the statement: the text run. The parameters of `sp_executesql` are variables of it |
| a `SELECT` written in the batch | the statement, as it is written |
| a variable the statement still names (`@days`) | a value of the program: what it was given, computed once when the program starts (a text written out given to a variable of another type, `DECLARE @from datetime = '2026-10-01'`, is a value of that type). One a person names as given from outside the text (the option `inputList`: a value a report screen gave) is a setting of the program (`Parameter.days`) |
| a variable never declared, and not named as given from outside | refused (`sql`), as SQL Server refuses it, wherever it stands (also inside the text a variable holds): never taken for a value given from outside, which a mistyped name would be. The error says the declared name closest to it (`Is it @date0F?`) and how a value given from outside is named |
| `'where name = ''' + @name + ''''`: a value not known before the batch runs, put into the text inside a text written out there | the statement names the variable: `where name = @name`; inside a longer text, joined to its parts: `like '%' + @name + '%'`. Both say what the batch built, a value holding a quote aside (which broke the original). A variable whose text is known stands as that text, as before |
| `IF @from <> '' SET @sql = @sql + 'and createdon >= ''' + @from + ''''` (one `SET`, or `BEGIN ... END` of them): a test added to the text only when a condition holds | the text holds the test either way, written so that it passes every row when the `IF` does not: `and (iif(@from <> '', 1, 0) = 0 or (createdon >= @from))` (`IIF`, since a condition that is unknown adds nothing, as one that is false). Said in a note. Only a test joined by `AND` has this rule: what it adds must start with `and` and hold nothing that ends a condition |
| `SET NOCOUNT ON`, `PRINT`, `USE`, `GO` | nothing: they change how SQL Server works, not what is answered |

A comment of the batch may hold anything, a quote and another comment included (`/* built and EXEC'd /* below */ */`): it opens no text, and ends where its own `*/` stands.

Refused (`convert`): a text built from data at run time in any other way; any other `IF` (one with `ELSE`, one that gives a variable another value or runs a statement), `WHILE`, a cursor, a table variable; `EXEC` of a stored procedure; statements that write; several results. Each character of the resolved statement keeps where it stood in the batch (`origin`), which is how every later problem and every step finds its place in the text given.

## The plan

One FetchXML query says a table, the tables joined to it by a key, and tests of their columns against values. So a statement becomes **reads**, each one FetchXML query, and **steps** computed on rows already read (`plan_build`):

```text
  1 read    answers (+ form settings, linked)      a row per step, in the order they run
  2 filter  the exact test of WHERE          ┄┄┐
  │                                            ▼   a read may take the keys of an earlier step
  │                         3 read    answer details, by the keys of 2
  │                         4 select  a column per question
  │                         5 group   one row per answer
  6 join    2 with 5  ◀──────────────────────┘
  7 select  the columns of the result
  8 output  the CSV file
```

| step | what it is of the statement |
| --- | --- |
| `read` | a table, with the joins and tests folded into its FetchXML |
| `filter` | the tests of `WHERE` the read could not say, as early as their tables are there |
| `join` | a join computed on rows read: with a read of another table, or with the rows of another `SELECT` (a common table expression, a query in `FROM`), by the equal values `ON` names and whatever else it says |
| `exists` | a query inside a condition (`EXISTS`, `IN (SELECT ...)`): each row with what the query answers for it, as a column the step after it tests ([below](#a-query-inside-a-condition)) |
| `split` | `CROSS` or `OUTER APPLY STRING_SPLIT(text, ',') s`: each row once per part of its text, the part as `s.value` (`Rows.Split`). A row whose text is `NULL` has no part: `CROSS APPLY` leaves it out, `OUTER APPLY` keeps it |
| `window` | the window functions of the `SELECT` list (`OVER`): each a column added to the rows, which the `select` step after it names |
| `group` | `GROUP BY`, the aggregates, `HAVING`: one row per group |
| `pivot` | `PIVOT`: one row per different values of the columns it does not name, a column per value of its list |
| `select` | the `SELECT` list: a row of columns computed |
| `distinct`, `order`, `top`, `prefix` | `DISTINCT`, `ORDER BY`, `TOP`; the columns of a query in `FROM` named by its alias |
| `output` | the result written |

### What a read says itself

The FetchXML of a read is written by the translation of sql2fetchxml ([s2f_impl_translate.md](s2f_impl_translate.md)) from the part of the statement the plan folded into it, so both say a join and a test the same way. Only what every version of Dataverse reads is used: no `valueof`, no `entityname`, no link type `in`.

| folded into the FetchXML | kept for a step |
| --- | --- |
| an inner or left join of a table **on its own primary key** (at most one row is found), to a table already in the read, whose `ON` tests nothing else but its own columns against values: a `link-entity` | any other join. A join that may find several rows is a read of its own: paging a query whose link-entity multiplies rows can lose rows (the option `isLinkMany` folds it all the same, paged by page number) |
| a test of `WHERE` on a column as it is stored against a value written out, of the first table or of a table inner joined all the way up; of a table inner joined and read on its own, by its own read (an inner join keeps a row of it only where `WHERE` would) | a test of an outer joined table, of a label, of something computed; a comparison of two columns |
| a **narrowing** of a test it cannot say exactly (below) | the exact test, always |

A join folded is read before the joins computed afterwards, whatever their order in the statement: joins whose `ON` names only what stands before them answer the same rows in either order.

What an **inner join tests, in its `ON`, of the tables before it** and not of its own (`FROM a INNER JOIN b ON a.id = b.id AND a.statecode = 0`) is a test of `WHERE`: an inner join keeps a row only where its `ON` holds. It is taken out of the join (`on_where_list`), so the read of the table it tests says it, and the join can still fold. `1 = 1`, written so that a test can be added after it, tests nothing and is left out.

**Narrowing.** A test against a value computed when the program runs (`createdon >= @since`, `DATEADD(hour, 9, createdon) >= @since`), or of the day of a date (`CONVERT(varchar(10), DATEADD(hour, 9, modifiedon), 120) >= CONVERT(varchar(10), DATEADD(dd, -15, GETDATE()), 120)`), is not one FetchXML can say. The read then tests the column against a bound that keeps every row the exact test keeps (`modifiedon >= {modifiedon_from}`, the value computed by the program, a second wider), and the filter step after it tests exactly. A table inner joined and read on its own is narrowed the same way by a test of it alone (`e.createdon >= @since`). Without it the whole table would be read at every run.

**Reads by key.** A table or another `SELECT` joined to rows already read is asked only for the rows of their keys: its read gets an `in` condition holding `{keys}`, sent some keys at a time. This holds through the steps between the read and the join (a column passed on unchanged, a `GROUP BY` or a `PIVOT` of it, a window function partitioned by it: whole partitions are then left out, and the numbers of the others stay), and never past a `TOP`, a window function partitioned by anything else, or for a common table expression used twice. The option `isKeyedRead` turns it off.

**One read for several joins.** A script often joins one table once per value of a column, to turn rows into columns:

```sql
LEFT JOIN answer a1 ON a1.responseid = r.responseid AND a1.questionno = 1 AND a1.statecode = 0
LEFT JOIN answer a2 ON a2.responseid = r.responseid AND a2.questionno = 2 AND a2.statecode = 0   -- ... 50 of them
```

Joins of the same table by the same equal columns, differing only in what they test of it, share one read (`share_by_key`): it asks for the rows any of them tests for (what all test, once; what each tests besides, joined by `OR`, those that differ only in the value of one column said together as `IN`: `statecode = 0 AND questionno IN (1, 2, ...)`, or `kind = 9 OR (kind <> 9 AND questionno IN (1, 2, ...))` when one join tests something else), by the keys of the rows before the first of them. Its rows name their columns without an alias; each join step takes its own rows of them (`Rows.Where`, by the exact test of its `ON`) and names their columns by its alias. A join whose table is narrowed for itself is read for itself.

### Rows numbered, rows turned into columns

| in the T-SQL | in the plan |
| --- | --- |
| `ROW_NUMBER()`, `RANK()`, `DENSE_RANK() OVER (PARTITION BY ... ORDER BY ...)` | a `window` step before the `SELECT` list: the rows numbered in their partition (`Rows.Number`), not sorted. `NULL` comes first; rows equal in the order are numbered in the order they were read, which is said in a note (SQL Server promises no order among them either) |
| `COUNT(*)`, `SUM(x)`, `MIN`, `MAX`, `AVG OVER (PARTITION BY ...)` | the same step: the aggregate of its partition as a column of each row (`Rows.Over`) |
| `( SELECT a, k, v ... ) s PIVOT ( MAX(v) FOR k IN ([1], [2]) ) p` | a `pivot` step on the rows of the query: grouped by every column the `PIVOT` does not name (`a`), with `MAX(CASE WHEN k = '1' THEN v END)` as the column `1`. A value of the list is written as a name, so it is compared as a text, which a number or a date beside it reads as its own type |

Refused: a window function with a frame (`ROWS ...`), an aggregate with `ORDER BY` in its `OVER` (a running value), any other window function (`LAG`, `NTILE` ...), one in a `SELECT` with `GROUP BY` or anywhere but the `SELECT` list and `ORDER BY`; a `PIVOT` over a table or over a query answering `*` (the columns it groups by are not known); `UNPIVOT`.

### A query inside a condition

`EXISTS (SELECT ...)`, `NOT EXISTS`, `value IN (SELECT ...)` and `NOT IN` are answered for each row by a step of their own (`subquery_test`, `mark_step`), before the step that tests them:

```sql
LEFT JOIN note n ON n.objectid = c.id
  AND NOT EXISTS ( SELECT 1 FROM note n2 WHERE n2.objectid = n.objectid AND n2.createdon > n.createdon AND n2.kind = 1 )
```

| of the query | becomes |
| --- | --- |
| what it tests of its own tables (`n2.kind = 1`), its tables and joins | a block of its own, planned beside the rows it is tested for: `SELECT n2.objectid, n2.createdon FROM note n2 WHERE n2.kind = 1`, answering the columns its other tests name |
| a test that names a table around it by equal values (`n2.objectid = n.objectid`) | what its rows are looked up by; its read takes the keys of the rows it is tested for ([Reads by key](#what-a-read-says-itself)) |
| any other test naming a table around it (`n2.createdon > n.createdon`) | tested on the row joined with each row found |
| `EXISTS` | the column `#exists1` of the rows: true or false (`Rows.Exists`) |
| `value IN (SELECT column ...)` | the same step, comparing the value with the column of each row found: true, false, or unknown when none is equal and the value or one of them is `NULL`, so that `NOT IN` beside a `NULL` keeps no row, as in SQL Server |

Where it stands decides which rows it is answered for: in `WHERE` and in the `SELECT` list, the rows so far (once the tables it names are there); in the `ON` of a join, naming the table joined alone, the rows read of that table, tested before the join (a table of Dataverse; it is then read for itself, not shared); in the `ON` of an inner join otherwise, the rows joined. `TOP`, `DISTINCT` and `ORDER BY` of an `EXISTS` change nothing and are left out.

Refused: a query that groups or aggregates; one that names a table around it elsewhere than in a test of its `WHERE` joined by `AND`; one in the `ON` of a `LEFT JOIN` naming both sides; one in `HAVING` or beside `GROUP BY`; a query that answers a value (`(SELECT MAX(x) FROM t)` in an expression, or as the value of a variable).

### What the database has and the API has not

| in the T-SQL | in the plan |
| --- | --- |
| `JOIN EntityView ev ON ev.Name = 'table'` | left out: it only names a table |
| `JOIN StringMap sm ON t.col = sm.AttributeValue AND sm.AttributeName = 'col' AND ev.ObjectTypeCode = sm.ObjectTypeCode`; `sm.Value` | left out; `sm.Value` is the **label** of `t.col`, which the API answers with the row |
| `t.new_xname` (a column of the views of the database) | the label of `t.new_x`. Whether a column ending in `name` is such a label or a column of its own is known from the names read of a database (`database`), said by a person (the option `nameColumn`), else guessed and said in a warning |
| `( SELECT t.* FROM t ) x`, as the pre-filter of an SSRS report (`@CRM_Filtered...`) writes it | the table `t`, called `x` |
| `( SELECT t.* FROM t JOIN u ON ... WHERE ... ) x`: a pre-filter that filters by another table | the table `t`, called `x`, its joins and tests said beside those of the statement (`select_merge`), so the read of `t` says them itself (a join on a key: a `link-entity`). Only where the rows are the same: the query is the first table of its `SELECT` (inner and left joins inside), or is inner joined and holds only inner joins; its conditions name every column by its table. A table joined inside keeps its name unless a table of the statement has it (then `x_name`). What the query names besides `t.*` (`SELECT u.name AS owner, t.* ...`) is a column of `x` read from the table joined: `x.owner` is `u.name`; no other column of a table joined inside is named outside. Said in a note |
| `( SELECT c.*, u.name AS owner FROM a JOIN c ... ) x` where it cannot be read as its table (left joined, the `*` of a table joined inside) | the query it is, its `*` standing for the columns the `SELECT` around it names of `x` and the query does not name itself (`star_use_set`): the program reads named columns. One `*` of one table; of a common table expression (used in several places) it has no rule |
| `JOIN StringMap sm ON x.col = sm.AttributeValue ...` where `x` is another `SELECT` (a common table expression, a query in `FROM`) | left out as well: `x` answers the label with the column (`label_pass`: a column `col@label` of its rows), when `col` is a column of a table read from Dataverse that it passes on as it is, and of the table and column the `StringMap` names |
| a column written without its table, where the names of the database are not known | of the only table of the `SELECT`; else of the table the statement names it of elsewhere (`y.new_date` somewhere makes `new_date` a column of `y`), said in a note; else taken as a column of the first table, since it is a guess said in a warning: one warning per table, naming how many there are (a `SELECT` list may hold a hundred) |
| `FilteredAccount`, `AccountBase` | `account` |
| `WITH (NOLOCK)` | `no-lock="true"` |

Other metadata views (`AttributeView` ...), a StringMap joined any other way, a query that answers a value, `UNION`, `RIGHT` and `FULL JOIN`, `APPLY` of a query or of any function but `STRING_SPLIT` have no rule yet and are refused.

## The program

`csharp_file_list` writes the plan as a folder. Only `Batch.cs` and the queries are particular to a statement; the rest is the same for every program (`dmt/sql2fetchxml/csharp/`).

```text
{Name}/
  Batch.cs                 the plan: Run calls one method per step, in order; each method holds its T-SQL as a comment
  Query/01-table.fetchxml  the reads, as files the program reads beside itself
  Program.cs               connect, run the steps, write the CSV file; ends with 0, or 1 when anything failed
  Runtime/Sql.cs           what T-SQL means: NULL, comparison, one method per function
  Runtime/Rows.cs          a row; join, group, sort, number, split, exists
  Runtime/Dataverse.cs     a FetchXML query through the SDK, every page, as rows; the connection
  Runtime/Query.cs, Csv.cs, Settings.cs
  {Name}.csproj, batch.settings, README.md, plan.json, source/original.sql, source/statement.sql
```

- **An expression answers what SQL Server answered.** A value is an `object`, `NULL` is `null`, a condition is true, false or unknown (`bool?`), and each function of T-SQL is a method of `Sql` (`Sql.Left`, `Sql.DateAdd`, `Sql.Cast("varchar(10)", x, 120)`). `tsql_function.py` lists the functions that have a rule, for the plan and for the program alike; any other is refused where it stands.
- **A row** names its columns `alias.column`; a label is `alias.column@label`. A value is as the database holds it: a choice its number, a lookup the id it points at, a date and time in UTC.
- **The comments of the T-SQL are kept**: a comment beside a column (`--answered on`) is its label in the program and, on demand, the header of the CSV file (`OutputHeader = label`).
- **The SDK** is the option `sdk`: `dataverse-client` (.NET 8, `ServiceClient`: online) or `xrm-tooling` (.NET Framework 4.8, `CrmServiceClient`: on-premises and online). The sources are the same and keep to C# 7.3; `README.md` of the folder says how to build, set and schedule the program, and lists what the conversion decided.

What can differ from SQL Server whatever the statement is said in that README: the language of labels, the clock of `GETDATE()`, the collation texts are compared by, and the security of the account.

## Options

| option | default | |
| --- | --- | --- |
| `sdk` | `dataverse-client` | the SDK the program connects with |
| `isKeyedRead` | `true` | a joined table is read by the keys of the rows it is joined to |
| `isLinkMany` | `false` | a join that may find several rows is a link-entity too |
| `linkEntityMax` | `10` | the most link-entities of one query (0 to 15) |
| `nameColumn` | `{}` | `{ 'table.column': 'label' | 'column' }`: what a column ending in `name` is |
| `inputList` | `[]` | the variables given from outside the text (`['from', 'to']`, `@` or not): each a setting of the program (`Parameter.from`); any other variable never declared is an error |

A query kept says what it is written as (`target: csharp`) and keeps the options that differ from these (`csharpOption`: [s2f_impl_query.md](s2f_impl_query.md)).

## Checking a program

The tests (`tests/test_tsql2csharp.py`) check it at two depths:

| | needs | what is checked |
| --- | --- | --- |
| as text | nothing | the plan, the text of the program, that the brackets of every C# source close |
| compiled and run (`TestProgramRuns`) | a .NET SDK (`dotnet` on the path, or `DMT_DOTNET`); skipped without one | the program written from an example builds with no warning, and, run on a stand-in for Dataverse (`tests/tsql2csharp_harness/FakeService.cs`: rows held in memory, answered two a page, with the filters and link-entities of the query applied), writes exactly the rows the T-SQL would answer: the edge of the days kept to the second, the reads by key, the paging, the labels, the one read of several joins, the numbers of `ROW_NUMBER` in the order asked, the columns of a `PIVOT` |

The stand-in is not Dataverse: **a program is run beside its original before it replaces it**, both on the same data, their rows compared. Four examples are run ([Examples](s2f_impl.md#examples)), each with a folder of rows beside the stand-in (`tests/tsql2csharp_harness/{survey,question,topic,picture}/`: rows chosen so that every rule of the example decides something): the survey (`csharp-survey.sql`), the answers by question (`csharp-question.sql`), the enrollments by topic (`csharp-topic.sql`: a report script whose period is given by its screen) and the courses with their latest picture (`csharp-picture.sql`: queries inside conditions). A function added to `csharp/Sql.cs`, or a method to `csharp/Rows.cs`, is used by an example that is run, so that it is run.
