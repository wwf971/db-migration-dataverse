<!-- The design of db-migration-tool as a whole: what it is made of and how the parts meet. Each layer has a document of its own, named dmt_impl_{layer}.md, listed at the end; what is of sql2fetchxml alone is in s2f_impl.md and s2f_impl_{part}.md. -->

# db-migration-tool: Design

db-migration-tool (`dmt`) migrates data between two Dataverse databases (an on-premises source into an online target) from a **migration schema** kept as data in a react-doc doc page: a frontend object of the tool's own type, `db-migration.project-real`, whose items the views of react-doc's package cloud-dev-vis draw. It replaces what XrmToolBox and its plugins did by hand in the previous migration (`0-report-xrmtoolbox.md`): reading the schemas, loading the rows, counting, comparing.

```text
the project folder (dmt_impl_project.md)
  database/  connection/  secret/            the two databases, the API system each speaks, how each is reached
                                             and as whom (dmt_impl_connection.md)
  doc/  (a react-doc doc page)               the migration schema: a frontend object of the type
                                             db-migration.project-real; and per database a frontend object
                                             of what was read from it: the names of its tables, its option
                                             sets, its canvases (dmt_impl_schema.md, dmt_impl_doc_page.md)
        │ plan_derive: the schema joined with what was read of both databases
        ▼
  plan/{id}/plan.yaml                        what an execution does, every name resolved (dmt_impl_plan.md)
        │ execution/create: a locked copy
        ▼
  execution/{id}--{name}/                    a run of the plan: journal, batches, results, dead letters
                                             (dmt_impl_execution.md)
    verification/{id}--{name}/               the execution checked against the target (dmt_impl_verification.md)
```

## The layers

| Layer | What it does | Document |
| --- | --- | --- |
| configuration | validated app-wide settings in the data folder, shared by projects and connections | [dmt_impl_config.md](dmt_impl_config.md) |
| project | the folder of one migration, found by `dmt-project.yaml`; its resources as a graph, each with a path, each renamed by it; the data folder of a machine | [dmt_impl_project.md](dmt_impl_project.md) |
| connection | API systems (built in), databases, connections (method, url, authentication, options), secrets; the drivers that reach a database; a local database and a mock Web API to rehearse with | [dmt_impl_connection.md](dmt_impl_connection.md) |
| schema | what is read from a database, kept as the data items of its frontend object: the names of its tables and option sets, scans, canvases (made by a scan, or by hand); the migration schema read from its frontend object, checked against what was read, written from it | [dmt_impl_schema.md](dmt_impl_schema.md) |
| doc page | the doc page of a project through react-doc: made, served, written; the package declaring the type | [dmt_impl_doc_page.md](dmt_impl_doc_page.md) |
| plan | deriving a plan: names resolved, operators, lookups, ranks, phases and steps, problems | [dmt_impl_plan.md](dmt_impl_plan.md) |
| execution | the engine running a graph of steps with a journal; the steps of an execution; pause, stop, crash, resume; parallelism | [dmt_impl_execution.md](dmt_impl_execution.md) |
| verification | an execution checked from its own files and the target read back | [dmt_impl_verification.md](dmt_impl_verification.md) |
| message | what was asked of the tool and what it answered, as one log: a request sent to a resource, its reply under it | [dmt_impl_message.md](dmt_impl_message.md) |
| api | every capability is a named api; transports carry the calls (in-process, http, stdio) | [dmt_impl_api.md](dmt_impl_api.md) |
| cli | the command line over the apis | [dmt_impl_cli.md](dmt_impl_cli.md) |
| ui | the Electron app: a shell starting the backend, a React renderer over the http transport, whose pages are structure first (a path system, the graph around a resource, diagrams of react-doc's card diagram framework); the tools it holds | [dmt_impl_ui.md](dmt_impl_ui.md), [dmt_impl_ui_side.md](dmt_impl_ui_side.md) (the side panel) |
| sql2fetchxml | SQL to FetchXML: a SELECT statement written as the FetchXML query asking for the same rows; the queries a person keeps, with versions and groups. A tool of the app beside the migration, and an executable of its own | [s2f_impl.md](s2f_impl.md), and its parts `s2f_impl_{part}.md` |
| build | the executables the app is built into (build targets), how they are packaged, the build command, a build delivered to a test machine | [dmt_impl_build.md](dmt_impl_build.md) |
| example | a project of example data, to see everything work with no Dataverse at hand | [dmt_impl_example.md](dmt_impl_example.md) |
| plugins | built-in features registered through the layers' own registries (scans, apis, actions, panels, replies), so the core does not know them | [dmt_impl_plugin_option_set_export_excel.md](dmt_impl_plugin_option_set_export_excel.md) (the option-set Excel export) |

For someone using the tool rather than changing it there is a doc page, `main/guide/` (react-doc: `react-doc dev main/guide`): what the resources are and how they relate, as a diagram of scenes to walk through.

What is left for later is in one place, [dmt_impl_TODO.md](dmt_impl_TODO.md).

## Principles

- **The files are the truth.** A resource is a yaml file, a plan a yaml file, an execution a folder whose state is the replay of its journal. Nothing is kept in a process: the ui, the cli and a run read the same files, so any of them can be closed, killed or started again at any time.
- **One way to each capability.** The ui, the cli, another program and an agent all go through the same apis ([dmt_impl_api.md](dmt_impl_api.md)); a transport adds no logic.
- **Decoupled at the two ends.** How a database is reached is a driver behind one interface (the Web API now; SQL Server, the SOAP service, the TDS endpoint later: [Drivers](dmt_impl_connection.md#drivers)); how a client reaches the tool is a transport of the api registry ([Transports](dmt_impl_api.md#transports)).
- **Nothing is read from a database unasked.** Reading its schema is an action (a scan, a table put on a canvas); what was read says when, and is never taken for what the database is now ([The object of a database](dmt_impl_schema.md#the-object-of-a-database)).
- **The doc page stays react-doc's.** The tool reads the migration schema from its files but writes it only through react-doc, so every write is a version with its hash, as the asset layer wants ([dmt_impl_doc_page.md](dmt_impl_doc_page.md)); what the tool alone writes (the object of a database) it writes in the same files, itself. The views and editors of the schema are those of the package cloud-dev-vis: the app draws the schema with those very views, bundled from react-doc's source, and embeds the doc page for editing it, rather than drawing or editing the schema in a way of its own ([The diagrams](dmt_impl_ui.md#the-diagrams)).
- **Nothing is taken from the doc page it started from.** The tool was first designed beside the doc page `react-doc-db-migration`, which illustrates a migration; it reads, imports and copies nothing of it. Its type, its example and its data are its own; what it shares is react-doc and its package cloud-dev-vis, whose views draw the items of the migration schema ([What the real type adds](dmt_impl_schema.md#what-the-real-type-adds)).
- **Every task can be done twice.** A run that died is resumed by doing again what it had not journaled as done; every task is written so that doing it again writes the same rows to the same ids ([Idempotent tasks](dmt_impl_execution.md#idempotent-tasks)).

## The code

```text
main/
  backend/              python 3.8+, pyyaml, requests (dmt_impl_cli.md#running-it)
    script-cli/dmt      the command line, run from the source
    dmt/
      core/             the project, the resources (databases, connections, secrets, pools), their graph,
                        renaming, the data folder, errors
      driver/           the API systems, the interface of a driver, webapi, local, authentication, the registry
      local/            the local database (sqlite) and the mock Web API over it
      schema/           the neutral form of a schema and its comparisons, a frontend object read from disk
                        and written to it, the object of a database (name lists, scans, canvases), the
                        model of the migration schema, writing it through react-doc
      docpage/          react-doc: init, dev server, the asset api
      sql2fetchxml/     SQL to FetchXML: the statement read, translated, the queries kept
      plan/             deriving a plan, the operators, the store of plans
      run/              the instance (journal, lock, control) and the engine
      execution/        executions: their steps (handlers), a row through the plan, the runner
      verification/     verifications
      api/              the registry, the apis, the transports (http, stdio)
      example/          the example project and its fixture
      cli.py
    tests/              python -m unittest discover -s tests -t .
  app/                  the Electron app (dmt_impl_ui.md), built into its executables (dmt_impl_build.md)
    app-target.yaml     the build targets
    electron/           main process, preload
    frontend/           the renderer: React, mobx, vite
  react-doc-package/db-migration-tool/   the react-doc package declaring the types of the tool's frontend objects
  doc/                  these documents
```
