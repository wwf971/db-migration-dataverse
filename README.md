# db-migration-tool

Migrates data between Dataverse databases (an on-premises source → an online target). Its resources (doc/dmt_core.md): **databases** and what was read from them, **connections** and pools of accounts, **migration plans** of two databases, each one document kept in versions (its own tables, copied once from what was read; which target table each source table goes into, how every column and option set is processed, what is left out of the migration; what it compiles to, operator nodes and actions with dependencies, batches by ranges of ids, computed whenever it is read), **migration executions** of a plan (the plan frozen into a resource of its own; paused, given other accounts, resumed, surviving a killed process; a record found in the target is compared, never overwritten) and their **migration execution reports** (at any moment, written as a file of their own), **diagrams** explaining any of them, and the **config**. Beside the migration, a **migration check**: **migration check plans** saying, table by table, which rows of a source are looked for in a target and how each column is judged the same, their **migration check executions** in batches (one derived from another checks again the rows of some outcomes it found), and the **migration check execution reports** they leave (doc/chk_impl.md). Every resource is data items of a react-doc frontend object, the example and the real data in two partitions. A desktop app (Electron) and a command line, over one set of apis.

An introduction for whoever uses it, as a react-doc doc page: [`guide/`](guide/index.md) (`react-doc dev db-migration/guide`): the kinds of resources and how they relate, drawn as scenes.

Why it exists and what it replaces: `@react-doc-apps/0-report-xrmtoolbox.md` (beside the repository). The design: [`doc/dmt_impl.md`](doc/dmt_impl.md).

## Try it

```sh
cd db-migration/backend
script-cli/dmt example create ~/dmt-example              # a workspace holding an example (small-1): two local databases read, a migration plan, an execution of it, a migration check plan run
                                                          # --type medium: 36 tables, about 7000 rows (hierarchies, a cycle, N:N, tables renamed)
cd ~/dmt-example
DMT=…/main/backend/script-cli/dmt
$DMT mig-exec list                                          # the execution the example made
$DMT mig-exec done <execution id> manual.plugins-off        # its manual action, said done
$DMT mig-exec run <execution id> --action-limit 20          # some actions; ctrl-c pauses
$DMT mig-exec run <execution id>                            # goes on
$DMT mig-exec report <execution id>                         # created, same, conflict, failed by table
```

Over HTTP instead: `dmt local serve example/small-1/local-db/source --port 45201 --throttle-every 20` and the same for `target` on 45202, with an example made for it (`dmt example create DIR --webapi`: a database speaks one API system for good, so the databases behind the mock Web API are databases of their own), scan them (`dmt scan run <database id> scan-all`), make a migration plan of them (`dmt mig-plan create <source> <target>`). The example also has a pool of four connections to its target: bound to an execution, they work side by side.

The app (Material UI, and the diagrams of react-doc's card diagram framework, bundled from its checkout): `cd db-migration/app && npm install && npm run build:frontend && npm start` (its window is there at once; it finds a python and starts `dmt serve` beside it; from VS Code, unset `ELECTRON_RUN_AS_NODE`). It opens on the resources, not on a project: the landing page is a diagram of them in blocks, the side panel the graph around the one shown, the title bar of the window a header line holding the path and the controls; forms are dialogs. In a browser: [`doc/dmt_impl_ui.md`](doc/dmt_impl_ui.md#the-start). A Windows build sent to the test PC: `npm run build:win && python3 ../../copy_to_dest.py --example` (the scripts that deliver stand beside the repository) ([Delivering a build](doc/dmt_impl_build.md#delivering-a-build-to-a-test-machine)).

In the app examples are added to the workspace you work in, beside your own data, from *⋯ › Example data…*: an instance of a type (small, medium) as many times as wanted, each isolated from your data and from the others, reset or removed on its own, all shown or hidden together ([`doc/dmt_impl_example.md`](doc/dmt_impl_example.md)); *⋯ › Data folders…* says where the workspace keeps what. Several executables of one build may be open on one data folder: one window writes at a time, the others are covered until clicked ([`doc/dmt_impl_config.md`](doc/dmt_impl_config.md#several-windows-on-one-data-folder)).

Needs python 3.8+ with `pyyaml` and `requests>=2.32.3` (`python -m pip install -r backend/requirements.txt`; also `requests_ntlm` for NTLM), node for react-doc and the app, and react-doc (`DMT_REACT_DOC`, else the checkout beside this repository or beside the folder holding it; other places go into `reactDoc.pathCandidateList` of the configuration below). Windows HTTPS can opt into the system's trusted certificate authorities, including corporate roots, without disabling certificate verification.

**Migration check.** The app holds a tool answering whether every row of a source table is in a target table, and the same ([`doc/chk_impl.md`](doc/chk_impl.md)): a migration check plan is a series of check actions on the databases it is given, each with its row filter, how a row finds its row (the same id, or a key) and how each column is compared (the same value, through a pipeline of operators such as full width to half width, a lookup by id or name, an option set by value, label or map, or not at all); its rules are its own or taken from a migration plan. The example has one, already run: `script-cli/dmt check-exec list`, `script-cli/dmt check-exec report <execution id>`, and `script-cli/dmt check-plan create --mig-plan <plan id>` for another.

**SQL to FetchXML.** The app also holds a tool that writes a SELECT statement as the FetchXML query asking for the same rows, and keeps queries with versions and groups ([`doc/s2f_impl.md`](doc/s2f_impl.md)); from the command line, `echo "SELECT name FROM account WHERE statecode = 0" | script-cli/dmt sql translate`. T-SQL that one query cannot say (a batch run by `EXEC`, computed columns, a pivot) is written as a C# program that runs the FetchXML queries it needs and computes the rest, to be scheduled as a batch ([`doc/s2f_impl_tsql2csharp.md`](doc/s2f_impl_tsql2csharp.md)): `script-cli/dmt sql tsql2csharp dmt/sql2fetchxml/example/csharp-survey.sql --name "Course survey answers" --out ~/batch`. The app is built into three executables, `DbMigrationTool` (every tool), `MigrationCheck` (the migration check, with its input tool as its input mode) and `Sql2FetchXml` (that tool alone): `node script-build/run-build.js win [--target migration-check]` ([`doc/dmt_impl_build.md`](doc/dmt_impl_build.md)).

**Migration check input.** What a migration check runs is written by the people who know the tables, in a small tool of its own: plans, check actions (each a resource of its own), scopes and option set mappings, kept as YAML files of a format that stays fixed while the tools are refactored ([`doc/chk_impl_input_format.md`](doc/chk_impl_input_format.md)), in a folder apart from every other workspace (`data-input` beside `data`). They are sent as a pack (one zip) the Migration check reads, and each is written as an Excel workbook ([`doc/chk_impl_input.md`](doc/chk_impl_input.md)). It is a mode of the app (the header line switches to it; `app.modeDefault` of `config.yaml` says which mode an executable opens in) and an executable of its own.

**Migration check execution tool.** Where the check is run (production), a tool of its own does only that: it reads a pack or a plan file of Migration check input and a connection file of each database, runs the actions of the plan one by one at a person's press (a row count, a row comparison), and writes an output folder: per action its result and every row it read (the id alone for a row that is the same, the details for one that is not), per worker and batch a temporary file that says an attempt failed or was done again, the plan frozen beside them, and in every result the hash of the plan it came from. An output folder is examined later (did its results come from its plan?) and exported as one file (xlsx, json). It is Rust with a window of Tauri, one executable (`MigrationCheckExec`), in [`rust-check-exec/`](rust-check-exec/README.md); it keeps no data and needs neither python nor node on the machine ([`doc/chk_impl_exec_tool.md`](doc/chk_impl_exec_tool.md), its folder [`doc/chk_impl_exec_tool_output.md`](doc/chk_impl_exec_tool_output.md)).

App-wide settings live in the data folder's `config.yaml`, exposed by `config/get` and `config/update`. `network.trustWindowsCertificates` defaults to `false`; set it to `true` to opt into Windows trust instead of Requests' normal CA bundle. Certificate and hostname verification remain enabled either way. Restart the app after changing it. See [Application configuration](doc/dmt_impl_config.md).

## Tests

```sh
cd db-migration/backend && python3 -m unittest discover -s tests -t .
```

The Rust programs (one Cargo workspace, `Cargo.toml` at the root: the Migration check execution tool in `rust-check-exec/`, what it shares in `rust-common/`, and the Rust version of the app being written beside python and Electron: [`doc/dmt_impl_rust.md`](doc/dmt_impl_rust.md)): `cargo test --workspace`; the Migration check execution tool held against the Migration check itself by `python3 rust-check-exec/tests/reference_test.py` (after `cargo build -p chkexec --bin chkexec`; [`rust-check-exec/README.md`](rust-check-exec/README.md)).

App frontend regressions: from `app`, run `npm run test:frontend` (or `npm run test:diagrams` for diagrams alone). Electron data-location checks: `npm run test:electron`. These use existing tooling without changing the react-doc checkout.

Source runs and packaged builds inside this repository share the Git-ignored `data/` folder at the repository root. `DMT_DATA_DIR` explicitly selects another location. Close the app before backing up or migrating data; see [The data folder](doc/dmt_impl_ui.md#the-data-folder).

With a .NET SDK on the machine (`dotnet` on the path, or `DMT_DOTNET`), the C# program tsql2csharp writes is compiled and run on a stand-in for Dataverse; without one that test is skipped.

They build a workspace on disk (no react-doc needed), and make migration plans (their versions, their tables, what they compile to), executions (paused, bound to other accounts, killed with SIGKILL behind a throttled mock Web API, resumed, done twice) and their reports as files, migration check plans and their executions (before and after a migration, failed and resumed), the ETL operators each by its example, the config stack against react-doc's cases, diagrams imported and relinked, canvases, the graph of the resources, the layout before adopted, the data folder, and the http transport.

## Documents

| | |
| --- | --- |
| [dmt_core.md](doc/dmt_core.md) | **the core model**: the resources, how they relate, where they are kept; one document each: [database](doc/dmt_core_database.md), [connection](doc/dmt_core_connection.md), [scope](doc/dmt_core_scope.md), [plan](doc/dmt_core_plan.md) (what every plan shares), [mig_plan](doc/dmt_core_mig_plan.md), [mig_exec](doc/dmt_core_mig_exec.md), [diagram](doc/dmt_core_diagram.md), [config](doc/dmt_core_config.md) |
| [dmt_core_principle.md](doc/dmt_core_principle.md) | **the principles**, in one place: of the model, of the implementation, of the app, of leading a person through it (a questionnaire to make something, a control that cannot be used says why) |
| [dmt_impl.md](doc/dmt_impl.md) | the implementation: layers, the code |
| [dmt_impl_project.md](doc/dmt_impl_project.md) | the workspace folder, the workspace object, its resources as a graph with paths, the layout before, the data folder, what git keeps |
| [dmt_impl_connection.md](doc/dmt_impl_connection.md) | databases, connections, authentication, secrets, pools, drivers, the local database, the mock Web API |
| [dmt_impl_schema.md](doc/dmt_impl_schema.md) | the readings of a database as items: scans, canvases, versions, what is known |
| [dmt_impl_doc_page.md](doc/dmt_impl_doc_page.md) | the doc page of a workspace; the objects the tool writes in its files; the package of the types |
| [dmt_impl_execution.md](doc/dmt_impl_execution.md) | the engine: journal, pause / stop / crash / resume, steps of every run; the actions as steps; making it fast; what the runs did, a report as a file |
| [dmt_impl_message.md](doc/dmt_impl_message.md) | messages: a request sent to a resource, its reply, the log |
| [dmt_impl_api.md](doc/dmt_impl_api.md), [dmt_impl_cli.md](doc/dmt_impl_cli.md) | the apis and their transports; the command line |
| [dmt_impl_etl_ops.md](doc/dmt_impl_etl_ops.md) | the ETL operators: pipelines of steps on a value, values compared, row filters; used by the migration and by the migration check |
| [chk_impl.md](doc/chk_impl.md) | the migration check: migration check plans, their executions, their reports; its parts [actions](doc/chk_impl_action.md), [the tool](doc/chk_impl_ui.md) |
| [chk_impl_exec_tool.md](doc/chk_impl_exec_tool.md) | the Migration check execution tool (Rust, Tauri): a plan file run action by action into an output folder; [the output folder](doc/chk_impl_exec_tool_output.md) |
| [chk_impl_run_folder.md](doc/chk_impl_run_folder.md) | a folder for that tool, prepared by the app: a plan with the connections and pools of its databases |
| [s2f_impl.md](doc/s2f_impl.md) | SQL to FetchXML, and its parts `s2f_impl_{part}.md` |
| [dmt_impl_ui.md](doc/dmt_impl_ui.md) | the Electron app: its start, the path system, the diagrams, the side panel and the overview, canvases, the forms, packaging |
| [dmt_impl_example.md](doc/dmt_impl_example.md) | the example data: types of example, instances of them each a data folder the app manages, isolated from everything else |
| [dmt_impl_TODO.md](doc/dmt_impl_TODO.md) | what is left for later |
