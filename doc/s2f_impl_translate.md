<!-- sql2fetchxml: the translation of a SELECT statement into FetchXML: what becomes what, what is refused and how it is said. Parent document: s2f_impl.md -->

# sql2fetchxml, the Translation: Design

`dmt/sql2fetchxml/sql_parse.py` reads the statement; `sql_translate.py` writes the FetchXML.

```text
sql_translate(sql, lookup?)
  -> sql_parse(sql)                      the statement as a tree; a syntax error stops here, saying where
  -> FetchBuilder.build()
       the tables         FROM is the entity, each JOIN a link-entity under the table it joins
       the SELECT list    attributes; with an aggregate or GROUP BY, aggregates and groups
       WHERE              filters and conditions, each put where it means the same as in SQL
       ORDER BY           orders
       TOP, OFFSET, DISTINCT, hints   the attributes of fetch
  -> { isOk, isSqlValid, fetchXml, problemList, table, isAggregate }
```

**A statement is never half translated.** Each part is translated on its own, so every problem of a statement is listed at once; with one error there is no FetchXML at all, since a query that silently asks for something else is worse than none.

## Problems

A **problem** is `{ level, kind, text, offset, length, line, column, tagList }`: it points at the place in the text.

| level | means | example |
| --- | --- | --- |
| `error` | no FetchXML is given | see its two kinds below |
| `warning` | translated, but something needs a look | a parameter written as it is (`@since`), a column the database does not have, a column without its table while tables are joined |
| `note` | a choice the translation made | the column `COUNT(*)` counts, a newer feature of FetchXML used |

**An error says which of two things is wrong** (`kind`), since they call for different answers:

| kind | means | example | what a person does |
| --- | --- | --- | --- |
| `sql` | the statement itself is wrong: it is not SQL as it can be read, or it names what it does not have | a missing `FROM`, `WHERE` with nothing after it, a table alias nobody declared, a column neither aggregated nor grouped by | corrects the SQL |
| `fetchxml` | **the statement is valid SQL, and FetchXML has no way to say it** | `HAVING`, `revenue * 2`, `UNION`, `RIGHT JOIN` | rewrites the query within what FetchXML can say, or computes that part after reading the rows; the text of the error says which |

`isSqlValid` is true when no error is of the kind `sql`: what stops the translation, if anything, is FetchXML alone. The app says the two cases apart ([The hints](s2f_impl_ui.md#the-hints)).

**A problem may carry tags** (`tagList`, ids of `TAG_LIST` in `sql_translate.py`), said by the code that raises it (`warn(..., tag_list=[...])`), never inferred from its words. The app draws each as a badge from its registry (`PROBLEM_TAG` of `sql2fetchxml-context.js`), counts them in its summaries, and a copied line says them after the place: `[warning] 50:2 (not critical) the reason`. A new tag is a line of both.

| tag | means | given to |
| --- | --- | --- |
| `not-critical` | a warning about a guess the usual case bears out: the result is right unless the guess is wrong | a column `{x}name` taken as the label of `x`, a table `{x}Base` taken as `x`, a variable declared without a value (NULL), a column named for want of a name or renamed for a duplicate |

## What becomes what

| SQL | FetchXML |
| --- | --- |
| `FROM account`, `dbo.account`, `[Account]` | `<entity name="account">`: names are lowercase, a schema is dropped. `archive.account` reads long-term retention (`datasource="retained"`), `bin.account` deleted rows |
| `SELECT a, b` / `*` / `c.*` / `a AS x` | `<attribute name>` in the element of its table / `<all-attributes>` in every table / in that table / `alias="x"` |
| `JOIN b ON b.y = a.x` | `<link-entity name="b" from="y" to="x" alias>` **under the element of `a`**: `from` is the joined table's column, `to` its parent's, whichever side of `=` each is written on. `INNER` is `link-type="inner"`, `LEFT` `"outer"` |
| more in `ON` | a filter inside the link-entity, when it tests the joined table alone; for an inner join, anything else is treated as `WHERE` |
| `WHERE a = 1 AND (b > 2 OR c < 3)` | `<filter type="and">` holding conditions and nested filters |
| `=  <>  <  <=  >  >=` | `eq ne lt le gt ge`; a value on the left turns the operator round |
| `LIKE 'A%'`, `IN (1, 2)`, `BETWEEN 1 AND 5`, `IS NULL` and their `NOT` | `like`, `in`, `between`, `null`, and `not-like`, `not-in`, `not-between`, `not-null` |
| `NOT (...)` | pushed down: `and` and `or` swap, each condition takes its opposite operator |
| `a.x = a.y` | `valueof="y"`; across tables `valueof="alias.y"` (note: a newer feature) |
| `createdon = lastxdays(7)`, `ownerid = equserid()` | an operator of FetchXML that SQL has no word for, written as a function: its name without hyphens (`last-x-days` is `lastxdays`). `ownerid = CURRENT_USER` is `eq-userid` |
| `x IN (SELECT y FROM t WHERE ...)`, `EXISTS (SELECT ... WHERE t.y = a.x)` | a link-entity of `link-type="in"` / `"exists"`: it tests, and answers no column (note: a newer feature) |
| `NOT IN (SELECT ...)`, `NOT EXISTS (...)` | an outer link-entity, and on the entity the condition that its row is missing |
| `COUNT(*)`, `COUNT(x)`, `COUNT(DISTINCT x)`, `SUM AVG MIN MAX` | `aggregate="count"` on the primary key, `countcolumn`, `countcolumn` with `distinct`, `sum avg min max`; `<fetch aggregate="true">` |
| `GROUP BY x`, `GROUP BY YEAR(d)`, `DATEPART(quarter, d)` | `groupby="true"`, with `dategrouping="year"` … (year, quarter, month, week, day) |
| `ORDER BY x DESC`, by an alias, by position (`ORDER BY 2`) | `<order attribute descending>`; in an aggregate query `<order alias>` |
| `TOP 10` | `top="10"` (at most 5000) |
| `OFFSET 50 ROWS FETCH NEXT 25 ROWS ONLY` | `count="25" page="3"`: whole pages only |
| `DISTINCT`, `WITH (NOLOCK)`, `OPTION (FORCE ORDER)` | `distinct="true"`, `no-lock="true"`, `options="ForceOrder"` |

## Where a condition stands

SQL tests `WHERE` after the joins. FetchXML has two places for a condition, and they do not mean the same for an outer join:

```text
a filter inside a link-entity      tested while joining: what ON says
a filter of the entity             tested after the joins: what WHERE says; a condition on a joined
                                   table names it there (entityname="alias")
```

So a condition of `WHERE` on a table that is **inner joined** all the way up goes into that table's own filter (the two places mean the same there, and every version of Dataverse reads it). On an **outer joined** table it stays on the entity with `entityname`: `WHERE c.contactid IS NULL` after a `LEFT JOIN` must find the rows with no contact, which a filter inside the link-entity would not.

## Empty values

In SQL a row whose column is empty passes no test on it, `<>` and `NOT LIKE` included. FetchXML's negative operators keep such rows, as *does not equal* of a view does. So `ne`, `not-like`, `not-in` and `not-between` are each written with a `not-null` on the same column, and the query answers what the SQL means.

## What FetchXML cannot say

Refused, each where it stands, with what to do instead; each is an error of the kind `fetchxml`, so the statement is still said to be valid SQL:

| | |
| --- | --- |
| computing | arithmetic, text and date functions, `CASE`, `CAST`, in `SELECT`, `WHERE`, `GROUP BY` or `ORDER BY`. FetchXML answers and tests columns as they are stored |
| after aggregating | `HAVING`, window functions (`OVER`) |
| several queries | `UNION`, `EXCEPT`, `INTERSECT`, a common table expression (`WITH`), a query in `FROM`, a scalar query |
| joins | `RIGHT`, `FULL`, `CROSS JOIN`, `APPLY`, tables listed with a comma, a join on anything but two equal columns, a test of another table in the `ON` of a `LEFT JOIN` |
| paging | `OFFSET` that is not a multiple of the rows fetched, `TOP ... PERCENT`, `WITH TIES` |
| anything but `SELECT` | `INSERT`, `UPDATE`, `DELETE`: FetchXML reads |
| a query inside a condition | anywhere but among the conditions that must all hold (the top of `WHERE`, joined by `AND`) |

**Newer features.** Some of what is written exists in Dataverse online and may be refused by an on-premises server: `valueof`, the link types `in` and `exists`, `entityname` on an order (an order by a joined table standing before one by the first table). Each is said in a note, so a query meant for an on-premises database can be rewritten without them.

## The names of a database

Without knowing the database, names are taken as written. Given a database of the workspace (`database`), the translation looks its names up in **what was read of it** ([The object of a database](dmt_impl_schema.md#the-object-of-a-database)); nothing is read from the database then:

- `COUNT(*)` counts the real primary key of the table (else `{table}id` is taken, with a note; the tables of activities are known to share `activityid`);
- a table the database does not have, and a column a table read on a canvas does not have, are warnings;
- a column written without its table, while tables are joined, is given to the table that has it.
