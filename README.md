# db-migration-tool

Migrates data between two Dataverse databases (an on-premises source → an online target) from a **migration schema** kept as data in a react-doc doc page: a frontend object of the tool's own type (`db-migration.project-real`), drawn with the views of react-doc's package cloud-dev-vis. It registers databases and connections, reads their schemas, lets them be looked at on canvases, derives a plan from the migration schema, executes it in phases (paused, resumed, surviving a killed process), and verifies what it did. A desktop app (Electron) and a command line, over one set of apis.

An introduction for whoever uses it, as a react-doc doc page: [`guide/`](guide/index.md) (`react-doc dev main/guide`): the kinds of resources and how they relate, drawn as scenes.

Why it exists and what it replaces: [`../0-report-xrmtoolbox.md`](../0-report-xrmtoolbox.md). The design: [`doc/dmt_impl.md`](doc/dmt_impl.md).

## Try it

```sh
cd main/backend
script-cli/dmt example create ~/dmt-example             # the example's schema made executable, two local databases
cd ~/dmt-example
DMT=…/main/backend/script-cli/dmt
$DMT plan derive <source id> <target id> --name "rehearsal 1"     # the ids are printed by example create
$DMT execution create <plan id>
$DMT execution run <execution id> --until-phase extract     # a phase at a time; ctrl-c pauses
$DMT execution run <execution id>                           # resumes
$DMT verification create <execution id> && $DMT verification run <execution id> <verification id>
```

Over HTTP instead: `dmt local serve local-db/source --port 45201 --throttle-every 20` and the same for `target` on 45202, with an example made for it (`dmt example create DIR --webapi`: a database speaks one API system for good, so the databases behind the mock Web API are databases of their own), scan them (`dmt scan run <database id> scan-all`), and derive. The example also has a pool of four connections to its target: bound to an execution, they work side by side.

The app (Material UI, and the diagrams of react-doc's card diagram framework, bundled from its checkout): `cd main/app && npm install && npm run build:frontend && npm start` (its window is there at once; it finds a python and starts `dmt serve` beside it; from VS Code, unset `ELECTRON_RUN_AS_NODE`). It opens on the resources, not on a project: the landing page is a diagram of them in blocks, the side panel the graph around the one shown, the title bar of the window a header line holding the path and the controls; forms are dialogs. In a browser: [`doc/dmt_impl_ui.md`](doc/dmt_impl_ui.md#the-start). A Windows build sent to the test PC: `npm run build:win && python3 ../../copy_to_dest.py --example` (the scripts that deliver stand beside the repository) ([Delivering a build](doc/dmt_impl_build.md#delivering-a-build-to-a-test-machine)).

Needs python 3.8+ with `pyyaml` and `requests>=2.32.3` (`python -m pip install -r backend/requirements.txt`; also `requests_ntlm` for NTLM), node for react-doc and the app, and react-doc (`DMT_REACT_DOC`, else the checkout beside this repository or beside the folder holding it; other places go into `reactDoc.pathCandidateList` of the configuration below). Windows HTTPS can opt into the system's trusted certificate authorities, including corporate roots, without disabling certificate verification.

**SQL to FetchXML.** The app also holds a tool that writes a SELECT statement as the FetchXML query asking for the same rows, and keeps queries with versions and groups ([`doc/s2f_impl.md`](doc/s2f_impl.md)); from the command line, `echo "SELECT name FROM account WHERE statecode = 0" | script-cli/dmt sql translate`. The app is built into two executables, `DbMigrationTool` (both tools) and `Sql2FetchXml` (that tool alone): `node script-build/run-build.js win [--target sql2fetchxml]` ([`doc/dmt_impl_build.md`](doc/dmt_impl_build.md)).

App-wide settings live in the data folder's `config.yaml`, exposed by `config/get` and `config/update`. `network.trustWindowsCertificates` defaults to `false`; set it to `true` to opt into Windows trust instead of Requests' normal CA bundle. Certificate and hostname verification remain enabled either way. Restart the app after changing it. See [Application configuration](doc/dmt_impl_config.md).

## Tests

```sh
cd main/backend && python3 -m unittest discover -s tests -t .
```

App frontend regressions: from `app`, run `npm run test:frontend` (or `npm run test:diagrams` for diagrams alone). Electron data-location checks: `npm run test:electron`. These use existing tooling without changing the react-doc checkout.

Source runs and packaged builds inside this repository share the Git-ignored `data/` folder at the repository root. `DMT_DATA_DIR` explicitly selects another location. Close the app before backing up or migrating data; see [The data folder](doc/dmt_impl_ui.md#the-data-folder).

They build a project on disk (no react-doc needed), and run plans, executions (paused, killed with SIGKILL behind a throttled mock Web API, resumed), verifications, canvases, the graph of the resources, the data folder, and the http transport.

## Documents

| | |
| --- | --- |
| [dmt_impl.md](doc/dmt_impl.md) | the whole: layers, principles, the code |
| [dmt_impl_project.md](doc/dmt_impl_project.md) | the project folder, its resources as a graph with paths, the data folder, what git keeps |
| [dmt_impl_connection.md](doc/dmt_impl_connection.md) | databases, connections, authentication, secrets, drivers, the local database, the mock Web API |
| [dmt_impl_schema.md](doc/dmt_impl_schema.md) | what is read from a database (its object: name lists, scans, canvases); the migration schema read, checked, written; what the real type adds |
| [dmt_impl_doc_page.md](doc/dmt_impl_doc_page.md) | the doc page of a project through react-doc; the package of the type |
| [dmt_impl_plan.md](doc/dmt_impl_plan.md) | deriving a plan: tables, columns, operators, lookups, ranks, phases, options |
| [dmt_impl_execution.md](doc/dmt_impl_execution.md) | executions: journal, engine, steps, pause / stop / crash / resume, parallelism |
| [dmt_impl_verification.md](doc/dmt_impl_verification.md) | verifications |
| [dmt_impl_message.md](doc/dmt_impl_message.md) | messages: a request sent to a resource, its reply, the log |
| [dmt_impl_api.md](doc/dmt_impl_api.md), [dmt_impl_cli.md](doc/dmt_impl_cli.md) | the apis and their transports; the command line |
| [dmt_impl_ui.md](doc/dmt_impl_ui.md) | the Electron app: its start, the path system, the diagrams, the side panel and the overview, canvases, the forms, packaging |
| [dmt_impl_example.md](doc/dmt_impl_example.md) | the example project |
| [dmt_impl_TODO.md](doc/dmt_impl_TODO.md) | what is left for later |
