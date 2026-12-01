# What is left for later

Grouped by layer; the design documents point here. When an item is built, remove it (its design belongs in its document); when part of it is, say what is still missing.

## drivers

- **Reading Legacy from SQL Server** (its filtered views): a driver for the API system `sqlserver`, read-only, for when the Web API of Legacy is slow, missing (before 8.0) or Kerberos-only (0-report-xrmtoolbox.md §5.3).
- **The SOAP organization service** for a Legacy older than 8.0 (the API system `sdk-dotnet`), and the **TDS endpoint** of Cloud for reads in SQL (`tds`): both are listed as API systems already, not available.
- **Authentication**: AD FS (an internet-facing Legacy), a certificate instead of a client secret, a sign-in in a browser window without a code to type (the authorization code flow with a loopback redirect). Kerberos (`requests-gssapi`, `requests-negotiate-sspi`).
- **A lookup written empty on update** (`DELETE {set}({id})/{navigation}/$ref`); a lookup of several target tables (Customer, Owner) chosen by the value.
- **`CreateMultiple` / `UpsertMultiple`** where the target has them, beside `$batch`.

## core model

- **Scopes, further** ([dmt_core_scope.md](dmt_core_scope.md)): an option set scope on views of tables beside the table scope (the user's decision of 2026-11-29: table scopes alone for now).
- **A migration plan** ([dmt_core_mig_plan.md](dmt_core_mig_plan.md)): table maps proposed between tables of other names by the suggestions the migration check plan uses (`dmt/suggest`: `table_pair`, `column_match`; `map_propose` of `dmt/mig/mig_map.py` still goes by equal logical names); a column of a table map that reads two source columns (`format` covers only text); a filter of the source records per table (only active ones, a date range) as part of a table map; users mapped by an explicit table (`DOMAIN\user` → UPN where the names differ), not only by an operator; special tables (`activityparty`, `annotation` with its file, `connection`, currencies); the audit columns (createdby, modifiedby, modifiedon) restored after the migration (impersonation, `MSCRMCallerID`) as actions of their own; steps by hand placed between any two groups, not only before and after the migration.
- **A migration execution**: the records failed, done again as a new round of the actions holding them, after the source is fixed, without a new execution; a conflict resolved by a person (taken, the target's kept) and logged; its report (an item once the execution is over, `{exec}.report`) shown in the doc page of the workspace as a mode of its item.
- **Diagrams**: a diagram made in the app with the visual editor of the framework (today: its yaml); an animation block naming files of its doc page imported with them.
- **The config**: a layer of a partition bound to a remote storage point (an organization's defaults); the declarations shown in the doc page by react-doc's `AppConfigView` (they are written into the object already).
- **The layout before**: the migration object of the model before (`db-migration.project-real`) proposed as a migration plan, not only as a diagram.

## readings

- The data of each kind checked against a schema of its own (react-doc TODO `object-frontend-schema`).
- **Old versions of a large canvas** (the whole schema of a database is tens of megabytes a version) thinned out, keeping their changes; a scan stopped while it runs, and its progress kept in its message.
- A canvas of a person holding a global option set no column of its tables uses; a canvas across two databases.

## execution

- **Reading the next page while the last is written**, and `CreateMultiple` where the target has it.
- **Pools, further**: a migration execution working through the workers of a run as a migration check execution does (`dmt/run/worker.py`: a task hiring an account of each side, an account not answering taken out and asked again later, its batch given back), instead of `DriverPool` pinning an account to a thread; then which account did an action, kept with its outcomes and shown on its cell; adapting the concurrency to `x-ms-dop-hint` and to 429s (a worker throttled again and again rested a while, not only one that does not answer).
- **Plugin steps switched off and on** by the migration plan (`sdkmessageprocessingstep.statecode`) as actions, beside the bypass header.

## data folders and windows

- **Resource files, further** ([dmt_impl_file.md](dmt_impl_file.md)): the queries and T-SQL texts of SQL to FetchXML as files (they are items of another object, `db-migration.sql2fetchxml`: exported and imported through its store, an External file a folder of that object's own); a scope written alone and imported into another holder; a folder as a third container (the zip's layout, unpacked, for git to diff); the versions of a plan in its file, of either kind (today a file holds the head, and an External plan one version); a file opened as External in a browser (the backend choosing the path); a file changed on the disk merged with what is not saved, beyond reading it again or saving over it; the `.gitignore` of a workspace made before given the lines of the files opened (written only when absent); a local connection carried into another workspace said as such, rather than naming that workspace's folder.

- **More data folders of one's own**: a partition of the workspace object bound to another place (a folder shared by a team, a storage point of react-doc's asset storage layer) and read beside *Your data*, a person choosing where new resources go; an example instance kept in a folder of its own beside the workspace rather than inside the partition `example` of its object, once react-doc reads a partition bound to a local folder.
- **Example instances on the overview, apart**: two instances reached through the same built-in API system (*local database*) are drawn as one group of the linked view, since an API system joins what speaks it; drawn apart, a group per instance, the overview would say what the rule of isolation says.
- **More types of example**: a large one (hundreds of tables and option sets, tables of 100–200 columns, as production databases have), polymorphic lookups (a customer of account or contact, an owner of user or team) once a migration plan writes each to the table it names rather than to the first mapped one.
- **An account dragged from Accounts onto a pool** joins it (two trees of the side panel: a drag across them); pools put in order by a rank of their own.
- **Several windows, further**: a lease per workspace rather than per data folder (two windows on two workspaces need not cover each other); what the other window changed shown when the lease comes back, beyond reading everything again; the command line told when a window holds the lease.

## migration check

- **Depend by name, further** ([dmt_core_principle.md](dmt_core_principle.md#the-model)): the scene of an action drawing a column it expects that is not found (from what it expected, marked), so a line is drawn from it to another column there; a column not found offered the likeliest column of its table by the suggestions (`suggest/column/rank`), not only one of the same display name; a lookup whose table is not found pointed at another from the list of what is not found; what an option set mapping of the plan expects of its option sets (their options), said when one changes.
- **The tables of a plan, further** ([chk_impl.md](chk_impl.md#the-tables-of-a-plan)): two versions of a table compared column by column (today a version against its database as read); the scene of an action drawing the version it reads and offering the others where the table is drawn; a table of a migration check plan copied into another plan (each its own copy; a table of a migration plan given to it is copied in already); a column copied from another table of the plan; the option sets of the plan's own edited on a page of their own (today copied with the tables and kept as they were copied); a table of a file (`file/inspect` of a table on its own) taken into a plan by a drop.
- **Versions of a plan, further** ([chk_impl.md](chk_impl.md#a-document-in-versions)): two versions compared (actions added, removed, changed, rule by rule); a version removed (its number then kept, not its place); the scopes of a plan kept with its versions (today beside them: a version names a scope by its id, and holds the scope as it is now); a frozen plan opened as a new plan of its own.

- **A filter sent to the database** where its API can say it (`$filter` of the Web API), instead of every row of a range read and filtered by the tool ([Row filters](dmt_impl_etl_ops.md#row-filters)); only the columns a rule reads are asked for already.
- **The other direction**: rows of the target no row of the source is (today `row-count` says that there are more, not which); a check of the rows of an N:N relationship (an intersect table).
- **Lookups of several tables** (a customer of account or contact, an owner of user or team) compared by the records they refer to in the table each row's lookup names (its `@Microsoft.Dynamics.CRM.lookuplogicalname`), not in one table chosen per side; a pair of columns of the records referred to compared through steps, as a column rule is.
- **More ways to find a row**: an alternate key of the target asked of the database row by row for a very large target, instead of the keys of the whole target read once and kept in memory and in one file (`key/{action}.json`).
- **More kinds of actions** (`ACTION_KIND_LIST`): a column summed or its distinct values compared; an option set of one database held against the other's; a check of what a migration execution wrote, made from its outcomes (the check a migration does on its own records stays its own: [chk_impl.md](chk_impl.md)).
- **Accounts bound run by run** as a migration execution binds them (today a parameter names its connection or pool, and how many workers each connection is, in the plan, frozen with it); the batches each worker did kept in the report (today the journal says it, and the page of the execution shows the last run); a range of ids or a time (`modifiedon` after) as a parameter of a plan, so a plan is run for what changed since.
- **A report shown elsewhere**: as a mode of its item in the doc page of the workspace, as an Excel file beside its YAML, two reports of one plan held against each other (what was missing and is there now).
- **A report file** ([chk_impl.md](chk_impl.md#a-report-as-a-file)): the plan it holds taken in as a migration check plan of its own (a copy, its tables with it), so a plan a colleague ran can be run here; its run folder read from the zip where it lies instead of placed (a very large execution); what the runs printed carried whole, not its end.
- The scenes of a plan drawing a `row-count` action, and the batches of an execution on its lines as a migration plan draws its heatmaps; the words of the problems of a plan in the language of the app.

## sql2fetchxml

- **Running a query**: the FetchXML sent through a connection of a database of the workspace, its rows shown, page after page; the Web API request (`{entity set}?fetchXml=…`) to copy.
- **The other way**: a FetchXML query written as SQL.
- A query inside a condition anywhere in `WHERE` (the link types `any`, `not any` inside a filter); a target version chosen, so a query for an on-premises database is written without the newer features instead of with a note on each.
- Option set labels in conditions (`statuscodename = 'Active'`) looked up in the option sets read from the database; names completed while typing, from what was read of the database.
- A mode of `db-migration.sql2fetchxml` in the doc page, drawing a query with its FetchXML there; an export and import of queries as `.sql` files.
- The words of the problems in the language of the app.
- **tsql2csharp** ([s2f_impl_tsql2csharp.md](s2f_impl_tsql2csharp.md)): a plan run by the tool itself through a connection of the workspace, and its rows compared with the original's on the source database; rules for a query that answers a value (`(SELECT MAX(x) FROM t)`), a query inside a condition that groups, stands in `HAVING` or in the `ON` of a `LEFT JOIN` naming both sides, `UNION`, `RIGHT` and `FULL JOIN`, `APPLY` of a query, `UNPIVOT`, the other metadata views; `IF ... ELSE` and an `IF` that does anything but add a test to a text; a read narrowed by a test added by `IF` (it is tested after reading: the table is read whole when the value is given too); a variable given a value written out kept as a setting of the program with that value as its default; the label of a column passed through two `SELECT`s; the window functions that have none yet (a frame of rows, a running aggregate, `LAG`, `LEAD`, `NTILE`, one beside `GROUP BY`); a query in `FROM` answering `t.*` that is left joined, groups or names an aggregate, or holds a column written without its table (read as its table only where it is the first table or inner joined); the read of a table shared by the joins of one `SELECT` shared across common table expressions too; a plan of very many steps shown readable at first sight (fitted whole, a plan of seventy steps is small until it is zoomed); a narrowing pushed into a read through a common table expression; the other targets of the same plan (a FetchXML report, a plugin).
- **tsql2javascript** ([s2f_impl_tsql2javascript.md](s2f_impl_tsql2javascript.md)): a run against a real Dataverse (the shapes of the answers of the Web API are those of its documentation, checked on a stand-in only: the names of the annotations, `_column_value`, the paging cookie, `$batch`); other runtimes with the same `batch.js` (a page of a model-driven app through `Xrm.WebApi`, a function in the cloud with a managed identity); a whole number beyond 2^53 kept exact (now a number of JavaScript, refused as an overflow when arithmetic reaches it); a float column holding a whole value kept a float; `dmt sql tsql2javascript` on the command line beside `dmt sql tsql2csharp`.
- **The T-SQL texts** ([s2f_impl_tsql.md](s2f_impl_tsql.md)): a version shown beside another, the lines that differ; the queries bound to an older version moved to the latest together, each converted again first; a mode of the object in the doc page drawing a text with its versions and the queries bound to each.
- **The tree of a conversion, further**: groups in groups; several rows picked and moved or removed at once; a row dragged from the tree of one conversion to that of the other (it changes what the query is written as: today the switch on its page); the keyboard moving a row (Alt+arrows).
- **The lines of what a conversion says** cannot be selected as text by dragging (picking lines is what the pointer does there: a line is copied whole); the context of a conversion sent straight to where it is reported, instead of copied by hand.
- **One executable shared by the build targets** (a small launcher starting the first with `--target`), if the size of a second executable matters ([One folder, several executables](dmt_impl_build.md#one-folder-several-executables)).

## ui

- **Every form says why its action is greyed out** (`actionWhy` of `FormDialog`, [dmt_core_principle.md](dmt_core_principle.md#leading-a-person)): the forms of the migration check and of scopes do, and every button does, an `ActionButton` or a `Button` (checked by `app/frontend/tests/principle.test.mjs`); 31 forms of the migration, of sql2fetchxml, of the diagrams and of the export plugins do not yet. Once they do, the test checks forms too. Other makings of several choices that decide what comes next (a connection) asked as a questionnaire (`StepDialog`), as making a migration plan, adding its table maps and adding the actions of a migration check plan are.
- More of what is done on a resource as messages ([dmt_impl_message.md](dmt_impl_message.md#actions)): the notices of the app kept as notes; old messages moved out of the log by month.
- The reasons of errors, which the backend words in English, in the language of the app (a code and its values instead of a sentence).
- The scene shown of a canvas in the path of the app, so back and forward go through scenes too, and a link names a table of a canvas.
- A canvas of a person read again while it has unsaved changes keeps them (today the drawing is loaded anew); its lines routed around the cards a new table lands among.
- The window of the app remembered (its size and place), and a second window on another project.
- A diff of two versions of a canvas chosen freely (the changes between neighbours are kept), of two versions of a plan, in the app.
- The app with a python of its own, so a machine needs none.
