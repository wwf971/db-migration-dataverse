<!-- The design of db-migration-tool as a whole: what it is made of and how the parts meet. Its core model is dmt_core.md (one document per resource, dmt_core_{resource}.md); each layer has a document of its own, named dmt_impl_{layer}.md, listed below; what is of sql2fetchxml alone is in s2f_impl.md and s2f_impl_{part}.md, what is of the data check alone in chk_impl.md and chk_impl_{part}.md. -->

# db-migration-tool: Design

db-migration-tool (`dmt`) migrates data between Dataverse databases (an on-premises source into an online target, or within one database). **What it is about is its core model**, a small document of its own: [dmt_core.md](dmt_core.md), with one document per resource (`dmt_core_{resource}.md`). This document and the `dmt_impl_{layer}.md` beside it say how the layers implement that model. It replaces what XrmToolBox and its plugins did by hand in the previous migration (`0-report-xrmtoolbox.md`): reading the schemas, loading the rows, counting, comparing.

```text
the workspace folder (dmt_impl_project.md)
  dmt-project.yaml
  doc/  (a react-doc doc page)
    .doc-page/object-frontend/
      {id}--{name}/         the workspace object (db-migration.workspace): every resource as data items,
                            partitions example and real (dmt_core.md#where-it-is-kept)
                              database, connection, pool          (dmt_core_database.md, dmt_core_connection.md)
                              readings: table-list, choice-list, canvas, a version per reading
                              scope (of a database, of a check plan), table-order        (dmt_core_scope.md, dmt_core_database.md)
                              mig-schema + frozen readings + table and option set maps   (dmt_core_mig_schema.md)
                              mig-plan: operator nodes, actions, groups                  (dmt_core_mig_plan.md)
                              mig-exec: the plan version it runs, the accounts bound     (dmt_core_mig_exec.md)
                              diagram, diagram-source                                    (dmt_core_diagram.md)
                              check-plan + its actions and option set maps, check-exec + the plan
                              it froze + its report                                       (chk_impl.md)
      {id}--config/         the config object (app-config.config): config layers         (dmt_core_config.md)
  secret/                   the secrets of the connections
  run/{partition}/{exec}/   what the runs of an execution did: journal, record outcomes (dmt_impl_execution.md);
                            of a check execution: its batches, the outcome of every row (chk_impl.md#the-execution)
  message/                  what was asked of the tool and what it answered (dmt_impl_message.md)
  export/                   files made by actions (an ER diagram, an Excel list, a check report)
```

## The layers

| Layer | What it does | Document |
| --- | --- | --- |
| core model | the resources and how they relate: databases and their readings, scopes (what is of concern), connections and pools, migration schemas, plans, executions, diagrams, the config | [dmt_core.md](dmt_core.md) and `dmt_core_{resource}.md` |
| configuration | machine settings (`config.yaml`) and the remembered shape of the app (`ui-state.json`), in the data folder; the semantic config is a resource of the core | [dmt_impl_config.md](dmt_impl_config.md) |
| project | the workspace folder, found by `dmt-project.yaml`; the workspace object; its resources as a graph, each with a path, each renamed by it; the layout before, adopted; the data folder of a machine | [dmt_impl_project.md](dmt_impl_project.md) |
| connection | API systems (built in), databases, connections (method, url, authentication, options), secrets, pools; the drivers; a local database and a mock Web API to rehearse with | [dmt_impl_connection.md](dmt_impl_connection.md) |
| schema | the readings of a database as items of the workspace object: scans, canvases, versions, what is known | [dmt_impl_schema.md](dmt_impl_schema.md) |
| doc page | the doc page of a workspace through react-doc: made, served; objects written in its files by the tool itself; the package declaring their types | [dmt_impl_doc_page.md](dmt_impl_doc_page.md) |
| execution | the engine running a graph of steps with a journal: pause, stop, crash, resume, per-run steps; the actions of a plan as its steps | [dmt_impl_execution.md](dmt_impl_execution.md) |
| ETL operators | what is common to carrying values and to comparing them: the operators of a value and pipelines of them, values compared as their type means it, row filters; declared once for the backend and the app; the step editor, the filter editor, a pipeline drawn | [dmt_impl_etl_ops.md](dmt_impl_etl_ops.md) |
| data check | whether the rows of a source table are in a target table, and the same: check actions as functions answering a receipt, check plans on the databases they are given, executions in batches on the same engine, reports. A tool of the app beside the migration, and an executable of its own | [chk_impl.md](chk_impl.md), and its parts `chk_impl_{part}.md` |
| suggestions | what the tool tells from the names and types of tables and columns, proposed and never decided: the table of a target a source table corresponds to, the columns of two tables matched, the option sets some tables use | [dmt_impl_suggest.md](dmt_impl_suggest.md) |
| message | what was asked of the tool and what it answered, as one log: a request sent to a resource, its reply under it | [dmt_impl_message.md](dmt_impl_message.md) |
| api | every capability is a named api; transports carry the calls (in-process, http, stdio) | [dmt_impl_api.md](dmt_impl_api.md) |
| cli | the command line over the apis | [dmt_impl_cli.md](dmt_impl_cli.md) |
| ui | the Electron app: a shell starting the backend, a React renderer over the http transport, whose pages are structure first (a path system, the graph around a resource, diagrams of react-doc's card diagram framework); the tools it holds (the migration, the data check, SQL to FetchXML) | [dmt_impl_ui.md](dmt_impl_ui.md), [dmt_impl_ui_side.md](dmt_impl_ui_side.md) (the side panel) |
| sql2fetchxml | SQL to FetchXML: a SELECT statement written as the FetchXML query asking for the same rows; T-SQL beyond one query written as a C# program that runs as a batch (tsql2csharp); the queries a person keeps. A tool of the app beside the migration, and an executable of its own | [s2f_impl.md](s2f_impl.md), and its parts `s2f_impl_{part}.md` |
| build | the executables the app is built into (build targets), how they are packaged, the build command, a build delivered to a test machine | [dmt_impl_build.md](dmt_impl_build.md) |
| example | a workspace of example data, to see everything work with no Dataverse at hand | [dmt_impl_example.md](dmt_impl_example.md) |
| plugins | built-in features registered through the layers' own registries (scans, apis, actions, panels, replies), so the core does not know them | [dmt_impl_plugin_option_set_export_excel.md](dmt_impl_plugin_option_set_export_excel.md) (the option-set Excel export), [dmt_impl_plugin_er_diagram_html.md](dmt_impl_plugin_er_diagram_html.md) (the ER diagram as one HTML file), [dmt_impl_plugin_mig_table_order_excel.md](dmt_impl_plugin_mig_table_order_excel.md) (a migration order as Excel); what they share, the file and the Excel workbook: [dmt_impl_export_file.md](dmt_impl_export_file.md) |

How a desktop app built on react-doc is laid out in general (frontend objects as the semantic store, partitions, config objects, run data beside them): react-doc `main/doc_page_impl_desktop.md`; this tool is its first instance.

For someone using the tool rather than changing it there is a doc page, `main/guide/` (react-doc: `react-doc dev main/guide`): what the resources are and how they relate, as a diagram of scenes to walk through.

What is left for later is in one place, [dmt_impl_TODO.md](dmt_impl_TODO.md).

## Principles

The principles of the model are in [dmt_core.md](dmt_core.md#principles) (freeze what is built on, roles belong to the relation, reading is an action, a problem never an exception, never overwrite in the target). Those of the implementation:

- **The files are the truth.** A resource is an item of a frontend object, an execution's state the replay of its journal. Nothing is kept in a process: the ui, the cli and a run read the same files, so any of them can be closed, killed or started again at any time.
- **One way to each capability.** The ui, the cli, another program and an agent all go through the same apis ([dmt_impl_api.md](dmt_impl_api.md)); a transport adds no logic.
- **Decoupled at the two ends.** How a database is reached is a driver behind one interface (the Web API now; SQL Server, the SOAP service, the TDS endpoint later: [Drivers](dmt_impl_connection.md#drivers)); how a client reaches the tool is a transport of the api registry ([Transports](dmt_impl_api.md#transports)).
- **The tool writes react-doc's files itself.** Every object of a workspace is written in the files of react-doc's asset layer by the tool (`dmt/schema/frontend_object_write.py`), a version per change, so react-doc reads them as any object and none has to run ([dmt_impl_doc_page.md](dmt_impl_doc_page.md#objects-the-tool-writes-itself)). The views of what it draws are those of react-doc's package cloud-dev-vis, bundled from its source ([The diagrams](dmt_impl_ui.md#the-diagrams)).
- **Nothing is taken from the doc page it started from.** The tool was first designed beside the doc page `react-doc-db-migration`, which illustrates a migration; it reads, imports and copies nothing of it unless a person imports one of its diagrams ([dmt_core_diagram.md](dmt_core_diagram.md)). Its types, its example and its data are its own.
- **Every action can be done twice.** A run that died is resumed by doing again what it had not journaled as done; a record found in the target is compared, never written twice ([dmt_core_mig_exec.md](dmt_core_mig_exec.md#a-record)).

## The code

```text
main/
  backend/              python 3.8+, pyyaml, requests (dmt_impl_cli.md#running-it)
    script-cli/dmt      the command line, run from the source
    dmt/
      core/             the project, the workspace object, the resources (databases, connections, secrets,
                        pools), their graph, renaming, the layout before adopted, the config object and
                        its stack (app_config.py, app_config_declare.yaml), the data folder, errors
      driver/           the API systems, the interface of a driver, webapi, local, authentication, the registry
      local/            the local database (sqlite) and the mock Web API over it
      schema/           the neutral form of a schema and its comparisons, a frontend object read from disk
                        and written to it, the readings of a database (name lists, scans, canvases), a
                        table as an item the views draw, the migration order of tables (mig_table_order.py)
      scope/            scopes: their items held against a reading (scope_match.py), their groups and how a
                        scope is named (scope_group.py), the scopes of a holder (scope_store.py), a reading
                        narrowed to what is of concern (scope_set.py)
      suggest/          suggestions: names compared, tables and columns matched, the option sets of tables
      docpage/          react-doc: init, dev server, the asset api
      sql2fetchxml/     SQL to FetchXML: the statement read, translated, T-SQL written as a C# program, the queries kept
      etl/              the ETL operators: declared (etl_op.yaml), applied (etl_op.py), values compared
                        (etl_compare.py), row filters (etl_filter.py)
      mig/              the migration: schemas (mig_schema.py), plans (mig_plan.py), executions (mig_exec.py and
                        the actions as steps of the engine, mig_exec_handler.py), diagrams (diagram.py)
      check/            the data check: actions (check_action.py), their rules (check_rule.py), plans
                        (check_plan.py), executions and reports (check_exec.py), its graph (check_graph.py)
      run/              the instance (journal, lock, control) and the engine; tables cut into ranges of ids
                        (id_range.py)
      api/              the registry, the apis, the transports (http, stdio)
      example/          the example workspace: the tables of its two databases, its rows, what a person decided
      cli.py
    tests/              python -m unittest discover -s tests -t .
  app/                  the Electron app (dmt_impl_ui.md), built into its executables (dmt_impl_build.md)
    app-target.yaml     the build targets
    electron/           main process, preload
    frontend/           the renderer: React, mobx, vite
  react-doc-package/db-migration-tool/   the react-doc package declaring the types of the tool's frontend objects
  doc/                  these documents
```
