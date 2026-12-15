<!-- The design of db-migration-tool as a whole: what it is made of and how the parts meet. Its core model is dmt_core.md (one document per resource, dmt_core_{resource}.md); each layer has a document of its own, named dmt_impl_{layer}.md, listed below; what is of sql2fetchxml alone is in s2f_impl.md and s2f_impl_{part}.md, what is of the migration check alone in chk_impl.md and chk_impl_{part}.md. -->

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
                              scope (of a database, of a plan)                           (dmt_core_scope.md)
                              mig-plan: one document in versions: its tables,            (dmt_core_plan.md, dmt_core_mig_plan.md)
                                table maps, option set mappings, steps by hand; its changes not saved beside it
                              mig-exec + the plan it froze + its report                  (dmt_core_mig_exec.md)
                              diagram, diagram-source                                    (dmt_core_diagram.md)
                              check-plan + its tables and actions, check-exec + the plan
                              it froze + its report                                      (chk_impl.md)
      {id}--config/         the config object (app-config.config): config layers         (dmt_core_config.md)
  secret/                   the secrets of the connections
  run/{partition}/{exec}/   what the runs of an execution did: journal, record outcomes (dmt_impl_execution.md);
                            of a migration check execution: its batches, the outcome of every row (chk_impl.md#the-execution)
  message/                  what was asked of the tool and what it answered (dmt_impl_message.md)
  export/                   files made by actions (an ER diagram, an Excel list, a report of an execution)
```

## The layers

| Layer | What it does | Document |
| --- | --- | --- |
| core model | the resources and how they relate: databases and their readings, scopes (what is of concern), connections and pools, plans (migration plans, migration check plans), their executions and reports, diagrams, the config | [dmt_core.md](dmt_core.md) and `dmt_core_{resource}.md` |
| configuration | machine settings (`config.yaml`) and the remembered shape of the app (`ui-state.json`), in the data folder; the semantic config is a resource of the core | [dmt_impl_config.md](dmt_impl_config.md) |
| project | the workspace folder, found by `dmt-project.yaml`; the workspace object; its resources as a graph, each with a path, each renamed by it; the layout before, adopted; the data folder of a machine | [dmt_impl_project.md](dmt_impl_project.md) |
| connection | API systems (built in), databases, connections (method, url, authentication, options), secrets, pools; the drivers; a local database and a mock Web API to rehearse with | [dmt_impl_connection.md](dmt_impl_connection.md) |
| schema | the readings of a database as items of the workspace object: scans, canvases, versions, what is known | [dmt_impl_schema.md](dmt_impl_schema.md) |
| doc page | the doc page of a workspace through react-doc: made, served; objects written in its files by the tool itself; the package declaring their types | [dmt_impl_doc_page.md](dmt_impl_doc_page.md) |
| tutorial | a doc page outside the tool (db-migration-doc, its portal Tutorial) found where the configuration says (a url, a static build), served to a frame of the app's window, said when not found | [dmt_impl_tutorial.md](dmt_impl_tutorial.md) |
| execution | the engine running a graph of steps with a journal: pause, stop, crash, resume, per-run steps; the actions of a migration plan as its steps; what the runs did, a report as a file | [dmt_impl_execution.md](dmt_impl_execution.md) |
| ETL operators | what is common to carrying values and to comparing them: the operators of a value and pipelines of them, values compared as their type means it, row filters; declared once for the backend and the app; the step editor, the filter editor, a pipeline drawn | [dmt_impl_etl_ops.md](dmt_impl_etl_ops.md) |
| logic expressions | AND, OR and NOT over leaves of an owner's, nested: judged, said, checked, edited (`LogicEditor`) and drawn (`LogicDiagram`) by one module; the row filters and the lookups held together by their records are its users | [dmt_impl_logic.md](dmt_impl_logic.md) |
| migration check | whether the rows of a source table are in a target table, and the same: check actions as functions answering a receipt, migration check plans on the databases they are given, their executions in batches on the same engine, their reports. A tool of the app beside the migration, and an executable of its own | [chk_impl.md](chk_impl.md), and its parts `chk_impl_{part}.md` |
| suggestions | what the tool tells from the names and types of tables and columns, proposed and never decided: the table of a target a source table corresponds to, the columns of two tables matched, the option sets some tables use | [dmt_impl_suggest.md](dmt_impl_suggest.md) |
| message | what was asked of the tool and what it answered, as one log: a request sent to a resource, its reply under it | [dmt_impl_message.md](dmt_impl_message.md) |
| api | every capability is a named api; transports carry the calls (in-process, http, stdio) | [dmt_impl_api.md](dmt_impl_api.md) |
| cli | the command line over the apis | [dmt_impl_cli.md](dmt_impl_cli.md) |
| ui | the Electron app: a shell starting the backend, a React renderer over the http transport, whose pages are structure first (a path system, the graph around a resource, diagrams of react-doc's card diagram framework); the tools it holds (the migration, the migration check, SQL to FetchXML) | [dmt_impl_ui.md](dmt_impl_ui.md), [dmt_impl_ui_side.md](dmt_impl_ui_side.md) (the side panel) |
| migration check input | what a migration check runs, written by other people in a small tool of a mode of its own (its data a folder apart) and sent as a pack: plans, check actions as resources of their own, scopes, option set mappings, in a format of its own that stays fixed while the tools are refactored; each written as an Excel workbook. An executable of its own | [chk_impl_input.md](chk_impl_input.md), [chk_impl_input_format.md](chk_impl_input_format.md), [chk_impl_input_ui.md](chk_impl_input_ui.md) |
| migration check execution tool | a plan file of the input format run where the check is run, by a tool of its own that needs nothing of the rest: Rust (the core a crate, the window Tauri), one file, no data of its own; the actions one by one at a person's press, an output folder whose results say the hash of the plan they came from, examined and exported later. The actions mean what they mean in the migration check, held against it row by row | [chk_impl_exec_tool.md](chk_impl_exec_tool.md), [chk_impl_exec_tool_output.md](chk_impl_exec_tool_output.md) |
| sql2fetchxml | SQL to FetchXML: a SELECT statement written as the FetchXML query asking for the same rows; T-SQL beyond one query written as a C# program that runs as a batch (tsql2csharp); the queries a person keeps. A tool of the app beside the migration, and an executable of its own | [s2f_impl.md](s2f_impl.md), and its parts `s2f_impl_{part}.md` |
| packs | whatever leaves a workspace as a file, of every tool: one zip of one thing or many, prepared and read in one panel of two panes; edited where it lies (External), or locked: the hash of every file kept in it, checked by every tool reading it, never unlocked, only copied unlocked | [dmt_impl_pack.md](dmt_impl_pack.md) |
| resource files | what a major resource puts into its entry of a pack (one YAML file, or a zip of a folder of YAML files); a pack opened as External (worked on where the file is, the file staying the truth: a temp beside it until Save, a back of what it held); the tool takes what it shows and says which tool takes the rest | [dmt_impl_file.md](dmt_impl_file.md) |
| yaml text | a YAML file a person may edit, written keeping their comments and layout: only what changed rewritten, by react-doc's YAML utilities run through their runner (Node.js, or the app's own Electron), else the backend's own dump, said | [dmt_impl_yaml_text.md](dmt_impl_yaml_text.md) |
| build | the executables the app is built into (build targets), how they are packaged, the build command, a build delivered to a test machine | [dmt_impl_build.md](dmt_impl_build.md) |
| Rust | the Rust programs of the repository in one Cargo workspace: what they share (`rust-common/`), the Migration check execution tool, and **the Rust version of the app** (a Rust backend and a window of Tauri over the same pages) written beside python and Electron and replacing them tool by tool | [dmt_impl_rust.md](dmt_impl_rust.md) |
| example | a workspace of example data, to see everything work with no Dataverse at hand | [dmt_impl_example.md](dmt_impl_example.md) |
| resources and plugins (**being built**: what is, its table *Status*) | every resource of a kind declared once: the items it holds and their types, its actions with what each takes and gives, its slots, how an item leaves it (a file, a special export); a plugin a kind in a folder of its own (`plugins/{id}/`), in python, Rust or both, run by either main program; the type system under it, general, in `types/` | [dmt_core_resource.md](dmt_core_resource.md), `types/README.md` |
| plugins | **small tools of their own a tool holds** (the plugin mechanism: a plugin a template, an instance a folder of data of its own, what it asks of its host named and tolerated when gone): [dmt_core_plugin.md](dmt_core_plugin.md), with [dmt_impl_plugin_query.md](dmt_impl_plugin_query.md) (a database asked directly) and [dmt_impl_plugin_table_compare.md](dmt_impl_plugin_table_compare.md) (two tables compared row by row). And the earlier, lighter thing called so: built-in features registered through the layers' own registries (scans, apis, actions, panels, replies), so the core does not know them | [dmt_impl_plugin_option_set_export_excel.md](dmt_impl_plugin_option_set_export_excel.md) (the option-set Excel export), [dmt_impl_plugin_er_diagram_html.md](dmt_impl_plugin_er_diagram_html.md) (the ER diagram as one HTML file), [dmt_impl_plugin_mig_table_order_excel.md](dmt_impl_plugin_mig_table_order_excel.md) (a migration order as Excel); what they share, the file and the Excel workbook: [dmt_impl_export_file.md](dmt_impl_export_file.md) |

How a desktop app built on react-doc is laid out in general (frontend objects as the semantic store, partitions, config objects, run data beside them): react-doc `main/doc_page_impl_desktop.md`; this tool is its first instance.

For someone using the tool rather than changing it there is a doc page, `db-migration/guide/` (react-doc: `react-doc dev db-migration/guide`): what the resources are and how they relate, as a diagram of scenes to walk through.

What is left for later is in one place, [dmt_impl_TODO.md](dmt_impl_TODO.md).

## Principles

**The principles of the tool are one document, [dmt_core_principle.md](dmt_core_principle.md)**: of the model, of the implementation ([The implementation](dmt_core_principle.md#the-implementation): the files are the truth, one way to each capability, decoupled at the two ends, the tool writes react-doc's files itself, nothing taken from the doc page it started from, every action can be done twice), of the app and of how a person is led through it. Every change keeps them.

## The code

```text
db-migration/
  types/                the type system, general (types/README.md): python/ (the package type_system), case/ (the cases every
                        language runs); rust/ to come
  plugins/              the plugins, a folder each (doc/dmt_core_resource.md#a-plugin): plugin.yaml, type/, python/, README.md
  backend/              python 3.8+, pyyaml, requests (dmt_impl_cli.md#running-it)
    script-cli/dmt      the command line, run from the source
    dmt/
      kind/             resources and plugins, the framework (dmt_core_resource.md): a kind declared (kind_declare.py), the
                        files of an instance (kind_store.py), a resource as the framework asks it (kind_resource.py),
                        references and what is found by type (kind_find.py), the kinds of the core (core/, core_database.py)
      core/             the project, the workspace object, the resources (databases, connections, secrets,
                        pools), their graph, renaming, the layout before adopted, the config object and
                        its stack (app_config.py, app_config_declare.yaml), the data folder, errors
      driver/           the API systems, the interface of a driver, webapi, local, authentication, the registry
      local/            the local database (sqlite) and the mock Web API over it
      schema/           the neutral form of a schema and its comparisons, a frontend object read from disk
                        and written to it, the readings of a database (name lists, scans, canvases), a
                        table as an item the views draw
      scope/            scopes: their items held against a reading (scope_match.py), their groups and how a
                        scope is named (scope_group.py), the scopes of a holder (scope_store.py), a reading
                        narrowed to what is of concern (scope_set.py)
      suggest/          suggestions: names compared, tables and columns matched, the option sets of tables
      docpage/          react-doc: init, dev server, the asset api
      sql2fetchxml/     SQL to FetchXML: the statement read, translated, T-SQL written as a C# program, the queries kept
      etl/              the ETL operators: declared (etl_op.yaml), applied (etl_op.py), values compared
                        (etl_compare.py), row filters (etl_filter.py)
      plan/             what every plan shares (dmt_core_plan.md): one document in versions (plan_document.py),
                        its tables (plan_table.py) and a table taken in (plan_take.py), what it depends on
                        (plan_depend.py), resolving (plan_resolve.py), option set mappings (plan_choice.py)
      mig/              the migration: plans (mig_plan.py; a table map, mig_map.py; what a plan compiles to,
                        mig_compile.py), executions (mig_exec.py and the actions as steps of the engine,
                        mig_exec_handler.py), reports (mig_report.py), diagrams (diagram.py)
      check/            the migration check: actions (check_action.py), their rules (check_rule.py), plans
                        (check_plan.py, check_depend.py), executions (check_exec.py), what their runs did
                        (check_log.py), reports (check_report.py), its graph (check_graph.py)
      run/              the instance (journal, lock, control) and the engine; the workers (worker.py); tables
                        cut into ranges of ids (id_range.py); what the runs did (run_log.py); a report as a
                        file (report_file.py)
      api/              the registry, the apis, the transports (http, stdio)
      example/          the example workspace: the tables of its two databases, its rows, what a person decided
      cli.py
    tests/              python -m unittest discover -s tests -t .
  app/                  the Electron app (dmt_impl_ui.md), built into its executables (dmt_impl_build.md)
    app-target.yaml     the build targets
    electron/           main process, preload
    frontend/           the renderer: React, mobx, vite
  react-doc-package/db-migration-tool/   the react-doc package declaring the types of the tool's frontend objects
  Cargo.toml            the Cargo workspace of every Rust program below (dmt_impl_rust.md); its build in target/
  rust-common/          what more than one Rust program uses: base, logic, etl, driver, pack, check (what a check action means)
  rust-check-exec/      the Migration check execution tool (chk_impl_exec_tool.md): Rust, apart from backend/ and app/
    core/               the crate chkexec: the engine of a run, the output folder, its apis; its command line
    app/                the window (src-tauri/, Tauri) and its page (frontend/: React, mobx, vite, the kit)
    tests/              held against the migration check itself (python: the backend as the reference, its mock Web API)
  rust-core/ rust-migration/ rust-check/ rust-check-input/ rust-sql2fetchxml/ rust-backend/ rust-app/
                        the Rust version of the app, being written (dmt_impl_rust.md#the-rust-version-of-the-app)
  doc/                  these documents
```
