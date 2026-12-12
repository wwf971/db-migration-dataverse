<!-- The api registry and its transports. Parent document: dmt_impl.md -->

# The Apis: Design

Every capability of the tool is an **api**: a name (`mig-exec/run`), parameters, an answer. The cli, the ui, another program and an agent all call the same apis; a transport only carries calls.

```text
dmt/api/registry.py    @api(name) registers fn(ctx, **param); api_call(name, param) checks the parameters,
                       opens the project, runs it, answers { code, data, message }
dmt/api/api_*.py       the apis, by layer
dmt/api/transport.py   http, stdio
```

## Answers

`{ code, data, message }`; `code` 0 is success:

| code | |
| --- | --- |
| 0 | done |
| -1 | the request is wrong: a value missing or of the wrong form, an unknown parameter |
| -2 | what it names does not exist |
| -3 | the state does not allow it now: it runs, it exists already |
| -4 | never allowed: a locked plan changed, a wrong token |
| -5 | a system outside the tool failed: a database, react-doc, the network |

**The project** of a call is its parameter `project` (a folder), else the default of the transport (the folder `dmt serve` was given, the current folder of the cli). `api/list` answers every api with its parameters.

## Transports

| transport | how | for |
| --- | --- | --- |
| in-process | `api_call(name, param)` | the cli (`dmt <group> <command>`, `dmt call <name> '<json>'`) |
| http | `dmt serve --port N --token T`: `POST /api/{name}` with the parameters as a JSON object, `GET /health`; on 127.0.0.1; with a token, every call carries `X-Dmt-Token`; it prints `{"event": "ready", "port", "url"}` once it listens. **The Rust backend's `dmt serve` (`rust-backend/src/serve.rs`) is the same transport**: the same requests, the same answers and refusals, what its registry lacks passed to a python `dmt serve` it starts ([dmt_impl_rust.md](dmt_impl_rust.md#passing-on)); it says what its start does first (`{"event": "status", "step", "text"}`) and names the python in its ready line | the Electron app (its main process makes the token; `DMT_BACKEND=rust`: the Rust one), the Rust window, a browser, the tests (`DMT_TEST_BACKEND`), any program |
| stdio | `dmt stdio`: a JSON object per line in `{ id, name, param }`, one per line out `{ id, answer }`, answered concurrently: `answer` is the answer of the api, `{ code, message, data }`, and the line around it names the call it answers | a parent process or an agent that would rather not open a port |

A new transport (Electron's ipc to a backend in the same process, a message queue) is a new carrier of `api_call`; a new capability is a new api, offered by every transport at once. A long run is never a long call: `mig-exec/run` (and `check/exec/run`) starts a process and answers ([Where it runs](dmt_impl_execution.md#the-engine)), and progress is read.

## Plugins

**A plugin of the mechanism** (a small tool of its own held by a tool, each instance of it a folder of data of its own: [dmt_core_plugin.md](dmt_core_plugin.md)) registers its apis as `plugin/{plugin}/…`, each taking `host` and `instance`; the mechanism's own are `plugin/list`, `plugin/instance/*`, `plugin/resource/*`. They are loaded with the rest (`plugin_load`).

**The earlier, lighter thing called a plugin** is an action added to a slot of a page, keeping nothing. Built-in plugins are loaded by `dmt/plugins/__init__.py` during registry initialization, after the apis of the core; a plugin registers its apis, actions and scans through the same registries as the core. The one there is, the option-set Excel export (`option_set_excel.py`: `option-set-excel/input`, `/export`, `/download`, and the action `database.option-sets.export`; it reads the versions of the core's option-set scan), is a document of its own: [dmt_impl_plugin_option_set_export_excel.md](dmt_impl_plugin_option_set_export_excel.md). The ER diagram as HTML (`er_diagram_html.py`: `er-diagram-html/input`, `/export`, `/download`, and the action `database.er.export`) likewise: [dmt_impl_plugin_er_diagram_html.md](dmt_impl_plugin_er_diagram_html.md); and a migration order as Excel (`mig_table_order_excel.py`: `mig-table-order-excel/export`, `/download`, and the action `database.order.export`): [dmt_impl_plugin_mig_table_order_excel.md](dmt_impl_plugin_mig_table_order_excel.md). They write their files, and their workbooks, through the export utilities (`dmt/util/export_file.py`, `dmt/util/excel.py`): [dmt_impl_export_file.md](dmt_impl_export_file.md).

## The apis by layer

| layer | apis |
| --- | --- |
| project | `project/init`, `project/get`, `project/update`, `project/open`, `project/graph`, `home/get`, `home/workspace`, `project/recent/list`, `project/forget`, `api/list`; the data folders `data/folder/list`; the example data `example/list` (its types, the instances held), `example/add { type }`, `example/reset { instance }`, `example/remove { instance }`, `example/create` (a new workspace holding an instance) ([dmt_impl_project.md](dmt_impl_project.md#data-folders)) |
| windows | `instance/state { target?, name? }`, `instance/take`: the windows working on the data folder, the one that may write ([dmt_impl_config.md](dmt_impl_config.md#several-windows-on-one-data-folder)); no project |
| configuration | `config/get`, `config/update`; the remembered shape: `ui-state/get`, `ui-state/update`, `ui-state/prune`, `ui-state/reset`, `ui-state/entry/list` (application-wide; no project required: [dmt_impl_config.md](dmt_impl_config.md)) |
| resource files | `file/kind/list` (no project), `file/inspect`, `file/export`, `file/download`, `file/import`, `file/open`, `file/list`, `file/get`, `file/save`, `file/discard`, `file/close` ([dmt_impl_file.md](dmt_impl_file.md#the-apis)); after any call that wrote, `api_call` writes the temp files of the files open as External (`external_sync`), whatever transport carried it |
| doc page | `doc/init`, `doc/server/status`, `doc/server/start`, `doc/server/stop` |
| connection | `database/*`, `database/connection/add`, `database/connection/remove`, `pool/*`, `pool/account/add`, `connection/*`, `connection/move { id, before?, after? }` (its place among the connections: its rank), `database/move { id, before?, after? }` (its place among the databases of its data folder), `connection/secret/set`, `connection/signin/start`, `connection/signin/poll`, `connection/environment/list`, `connection/test`, `connection/method/list` |
| readings | `database/table/*`, `database/choice/*`, `database/action/*`, `database/item/*`, `canvas/list`, `canvas/get`, `canvas/create`, `canvas/update`, `canvas/table/add`, `canvas/table/remove`, `canvas/save`, `canvas/refresh`, `canvas/duplicate`, `canvas/remove` ([dmt_impl_schema.md](dmt_impl_schema.md#the-apis)) |
| scopes, suggestions | `scope/list`, `/get`, `/candidate/list`, `/create`, `/update`, `/move`, `/item/add`, `/item/remove`, `/item/move`, `/missing/remove`, `/duplicate`, `/import`, `/import/candidate/list`, `/derive`, `/remove`, `scope/group/create`, `/group/update`, `/group/item/set`, `/group/remove`, `scope/ref/resolve`, `scope/select` ([dmt_core_scope.md](dmt_core_scope.md#the-apis)); `suggest/list`, `suggest/table/match`, `/table/pair`, `suggest/column/match`, `/column/rank` ([dmt_impl_suggest.md](dmt_impl_suggest.md#the-apis)) |
| migration order | `database/order/list`, `/run`, `/get`, `/remove` ([dmt_core_database.md](dmt_core_database.md#the-migration-order-of-tables)) |
| config | `app-config/get`, `app-config/set`, `app-config/layer/create`, `app-config/layer/update` ([dmt_core_config.md](dmt_core_config.md#the-apis)) |
| message | `message/send`, `message/list`, `message/note`, `message/action/list`, `message/stat`, `message/clear { keep? }` |
| plugins | the mechanism: `plugin/list { host }`, `plugin/instance/create`, `/rename`, `/remove`, `plugin/resource/list { host, type }`, `/resolve` ([dmt_core_plugin.md](dmt_core_plugin.md#the-apis)); Query: `plugin/query/home`, `/get`, `/create`, `/update`, `/duplicate`, `/remove`, `/translate`, `/run`, `/result/list`, `/get`, `/rows`, `/keep`, `/remove`, `/cancel`, `/excel`, `/excel/download` ([dmt_impl_plugin_query.md](dmt_impl_plugin_query.md#the-apis)); Table comparison: `plugin/table-compare/…` ([dmt_impl_plugin_table_compare.md](dmt_impl_plugin_table_compare.md)) |
| Excel plugin | `option-set-excel/input { id }`, `option-set-excel/export { id, itemKey?, version?, language?, columns?, kinds?, refresh?, fileName?, excludeBoolean? }`, `option-set-excel/download { exportId }` ([dmt_impl_plugin_option_set_export_excel.md](dmt_impl_plugin_option_set_export_excel.md#apis-and-the-action)); `mig-table-order-excel/export { id, order, language?, fileName? }`, `mig-table-order-excel/download { exportId }` ([dmt_impl_plugin_mig_table_order_excel.md](dmt_impl_plugin_mig_table_order_excel.md#apis-and-the-action)) |
| SQL to FetchXML | `sql2fetchxml/translate { sql, database? }`, `sql2fetchxml/tsql2csharp/convert { sql, name?, option?, database? }`, `/export`, `/zip`, `sql2fetchxml/example/list { target? }`, `sql2fetchxml/graph`, `sql2fetchxml/query/list`, `/get`, `/create`, `/update`, `/remove`, `sql2fetchxml/query/version/list`, `sql2fetchxml/query/head/set`, `sql2fetchxml/query/version/remove`, `sql2fetchxml/group/create`, `/update`, `/remove` ([s2f_impl.md](s2f_impl.md#the-apis)) |
| the ETL operators | `etl/op/list`, `etl/step/apply { stepList, value, row? }` ([dmt_impl_etl_ops.md](dmt_impl_etl_ops.md#in-the-app)) |
| migration plan | `mig-plan/list`, `/get`, `/create`, `/update`, `/move`, `/remove`; its versions `mig-plan/save`, `/discard`, `/version/list`, `/version/checkout`, `/version/alias/set`, `/version/compare`; its databases `/param/set`; its tables `/table/list`, `/table/get`, `/table/add`, `/table/set`, `/table/column/set`, `/table/column/remove`, `/table/version/add`, `/table/use`, `/table/remove`, `/choice/copy`; its table maps `/map/add`, `/map/get`, `/map/set`, `/map/column/set`, `/map/propose`, `/map/remove`; its option set mappings `/choice/propose`, `/choice/set`, `/choice/remove`; what it depends on `/localize`, `/depend/rebind`, `/depend/accept`, `/depend/drop` ([dmt_core_mig_plan.md](dmt_core_mig_plan.md#the-apis)) |
| migration execution | `mig-exec/list`, `/get`, `/frozen`, `/create`, `/update`, `/bind`, `/run`, `/pause`, `/exit`, `/manual/done`, `/event/list`, `/outcome/list`, `/report`, `/export`, `/export/size`, `/remove` ([dmt_core_mig_exec.md](dmt_core_mig_exec.md#the-apis)) |
| migration execution report | at any moment `mig-exec/report`, as a file `mig-exec/export`; read from files: `mig-report/list`, `/get`, `/plan`, `/exec`, `/outcome/list`, `/remove` ([dmt_core_mig_exec.md](dmt_core_mig_exec.md#its-report)) |
| migration check plan | `check/graph`, `check/action/kind/list`, `check/action/run`, `check/plan/list`, `/get`, `/create`, `/update`, `/move`, `/remove`; its versions `check/plan/save`, `/discard`, `/version/list`, `/version/checkout`, `/version/alias/set`, `/version/compare`; `/param/set`, `/param/remove`; its tables `/table/list`, `/table/get`, `/table/add`, `/table/set`, `/table/column/set`, `/table/column/remove`, `/table/version/add`, `/table/use`, `/table/remove`, `/choice/copy`; `/table-map/list`; its actions `/action/add`, `/action/get`, `/action/set`, `/action/inline`, `/action/remove`, `/action/run`; `/choice/get`, `/choice/propose`, `/choice/set`, `/choice/import`, `/choice/remove`; what it depends on `/localize`, `/depend/rebind`, `/depend/accept`, `/depend/drop` ([chk_impl.md](chk_impl.md#the-apis)) |
| migration check execution, its report | `check/exec/list`, `/get`, `/create`, `/update`, `/run`, `/pause`, `/frozen`, `/receipt`, `/outcome/list`, `/report`, `/export`, `/export/size`, `/remove`; read from files: `check/report/list`, `/get`, `/plan`, `/exec`, `/receipt`, `/outcome/list`, `/remove` ([chk_impl.md](chk_impl.md#the-apis)) |
| diagram | `diagram/list`, `/get`, `/create`, `/update`, `/move`, `/remove`, `/attach`, `/detach`, `diagram/source/list`, `/create`, `/update`, `/move`, `/scan`, `diagram/import`, `/refresh`, `/locate`, `/drop` ([dmt_core_diagram.md](dmt_core_diagram.md#the-apis)) |
