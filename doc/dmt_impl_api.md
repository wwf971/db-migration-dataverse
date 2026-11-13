<!-- The api registry and its transports. Parent document: dmt_impl.md -->

# The Apis: Design

Every capability of the tool is an **api**: a name (`execution/run`), parameters, an answer. The cli, the ui, another program and an agent all call the same apis; a transport only carries calls.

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
| http | `dmt serve --port N --token T`: `POST /api/{name}` with the parameters as a JSON object, `GET /health`; on 127.0.0.1; with a token, every call carries `X-Dmt-Token`; it prints `{"event": "ready", "port", "url"}` once it listens | the Electron app (its main process makes the token), a browser, any program |
| stdio | `dmt stdio`: a JSON object per line in `{ id, name, param }`, one per line out `{ id, code, data, message }`, answered concurrently | a parent process or an agent that would rather not open a port |

A new transport (Electron's ipc to a backend in the same process, a message queue) is a new carrier of `api_call`; a new capability is a new api, offered by every transport at once. A long run is never a long call: `execution/run` starts a process and answers ([Where it runs](dmt_impl_execution.md#the-engine)), and progress is read.

Built-in plugins are loaded by `dmt/plugins/__init__.py` during registry initialization, after the apis of the core; a plugin registers its apis, actions and scans through the same registries as the core. The one there is, the option-set Excel export (`option_set_excel.py`: `option-set-excel/input`, `/export`, `/download`, and the action `database.option-sets.export`; it reads the versions of the core's option-set scan), is a document of its own: [dmt_impl_plugin_option_set_export_excel.md](dmt_impl_plugin_option_set_export_excel.md).

## The apis by layer

| layer | apis |
| --- | --- |
| project | `project/init`, `project/get`, `project/update`, `project/open`, `project/graph`, `home/get`, `home/workspace`, `project/recent/list`, `project/forget`, `example/create`, `api/list` |
| configuration | `config/get`, `config/update`; the remembered shape: `ui-state/get`, `ui-state/update`, `ui-state/prune`, `ui-state/reset`, `ui-state/entry/list` (application-wide; no project required: [dmt_impl_config.md](dmt_impl_config.md)) |
| doc page | `doc/init`, `doc/server/status`, `doc/server/start`, `doc/server/stop` |
| connection | `database/*`, `database/connection/add`, `database/connection/remove`, `pool/*`, `pool/account/add`, `connection/*`, `connection/secret/set`, `connection/signin/start`, `connection/signin/poll`, `connection/environment/list`, `connection/test`, `connection/method/list` |
| schema | `database/table/*`, `database/choice/*`, `database/action/*`, `canvas/*`, `schema/get`, `schema/object/list`, `schema/bind`, `schema/create`, `schema/item/list`, `schema/item/get`, `schema/check`, `schema/import`, `schema/copy`, `canvas/list`, `canvas/get`, `canvas/create`, `canvas/update`, `canvas/table/add`, `canvas/table/remove`, `canvas/duplicate`, `canvas/remove` |
| message | `message/send`, `message/list`, `message/note`, `message/action/list` |
| Excel plugin | `option-set-excel/input { id }`, `option-set-excel/export { id, itemKey?, version?, language?, columns?, kinds?, refresh?, fileName?, excludeBoolean? }`, `option-set-excel/download { exportId }` ([dmt_impl_plugin_option_set_export_excel.md](dmt_impl_plugin_option_set_export_excel.md#apis-and-the-action)) |
| SQL to FetchXML | `sql2fetchxml/translate { sql, database? }`, `sql2fetchxml/graph`, `sql2fetchxml/query/list`, `/get`, `/create`, `/update`, `/remove`, `sql2fetchxml/query/version/list`, `sql2fetchxml/query/head/set`, `sql2fetchxml/query/version/remove`, `sql2fetchxml/group/create`, `/update`, `/remove` ([s2f_impl.md](s2f_impl.md#the-apis)) |
| plan | `plan/derive`, `plan/list`, `plan/get`, `plan/update`, `plan/remove` |
| execution | `execution/create`, `execution/update`, `execution/list`, `execution/get`, `execution/run`, `execution/pause`, `execution/stop`, `execution/event/list`, `execution/dlq`, `execution/report`, `execution/plan`, `execution/note` |
| verification | `verification/create`, `verification/list`, `verification/get`, `verification/run`, `verification/pause`, `verification/report` |
