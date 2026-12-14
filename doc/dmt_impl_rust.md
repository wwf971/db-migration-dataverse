<!-- The Rust programs of the repository: one Cargo workspace, what they share (rust-common/), and the Rust version of the app (a Rust backend and a Tauri window) written beside the python backend and the Electron app, replacing them tool by tool. How the port is done, in which order, and how it is held to the python tool. Parent document: dmt_impl.md -->

# The Rust Programs

The app is a python backend (`backend/`, ~47 000 lines, ~10 600 of tests) and an Electron window (`app/`: `electron/` ~550 lines, the pages `frontend/` ~36 000 lines). **Its Rust version is written beside them**: a backend in Rust and a window of Tauri over the same pages, replacing python and Electron **tool by tool**, the app working whole at every step. The Migration check execution tool (`rust-check-exec/`) is Rust already, and what it knows of a check is shared with the rest (`rust-common/`).

Why: the machine needs no python (today: python 3.8+ with pyyaml, requests and openpyxl); one executable of ~20-30 MB holds every tool (today a copy of Electron per build target: 204 MB each, 345 MB as one file); **one writing of what a check action means** instead of two kept in step by a test; a start without a backend process to find and wait for; large workspaces, YAML and Excel much faster. Runs against Dataverse are bound by the server: they are not why.

## The layout

**Every Rust program of the repository is a member of one Cargo workspace** (`Cargo.toml` at the root): one `Cargo.lock`, one build (`target/`, out of git), one version of each library (`[workspace.dependencies]`: a member says `serde_json.workspace = true`, never a version of its own), and what they share compiled once. The executables stay separate files; each carries its own copy of what it uses. **Every folder of Rust begins with `rust-`.**

<!--renderComp=DiagramText-->
```text
Cargo.toml              the workspace: its members, the libraries by name, the release profile
rust-common/            what more than one Rust program of the repository uses
  base/                 dmt-base     errors and their codes, values, GUIDs, YAML read as values, YAML and
                                     JSON written as python writes them
  logic/                dmt-logic    AND / OR / NOT
  etl/                  dmt-etl      the operators of a value, values compared, row filters
  driver/               dmt-driver   connections, sign-in, the Dataverse Web API, how much is asked at once;
                                     a local database of the app read (schema.json, data.sqlite)
  pack/                 dmt-pack     packs, a locked pack checked
  check/                dmt-check    what a check action means: the input format, a plan file, a plan
                                     compiled, an action run
rust-check-exec/        the Migration check execution tool (chkexec: its engine, its output folder, its apis;
                        app/: its window). It names the shared parts under the names they had (chkexec::compile)
rust-core/              dmt-core            the core of the Rust version of the app: the api registry, the project,
                                            the workspace object, resources, data folders, config, the lease, the
                                            engine of runs (run/: journal, lock, steps and tasks, workers, the log)
rust-migration/         dmt-migration       the tool migration
rust-check/             dmt-check-tool      the tool check (the migration check): its executions run on the engine,
                                            what an action means taken from rust-common/check
rust-check-input/       dmt-check-input     the tool check-input (Migration check input)
rust-sql2fetchxml/      dmt-sql2fetchxml    the tool sql2fetchxml (with tsql2csharp, tsql2javascript)
rust-backend/           dmt-backend         the registry of every tool; the command line `dmt` (call, list, serve):
                                            dmt serve, what it does not answer passed to python (#passing-on)
rust-app/src-tauri/     dmt-app             the window: Tauri over app/frontend, dmt serve in its own process
rust-app/script-build/                      its build into what is delivered (dmt_impl_build.md#the-rust-version)
```

<a id="rust-common"></a>

### rust-common

A library goes into `rust-common/` when **more than one Rust program of the repository uses it**; what one program alone uses stays in it. Each is a crate `dmt-{name}` in `rust-common/{name}/`, added to `members` and to `[workspace.dependencies]` of the root `Cargo.toml`. **A part is written once**: a Rust program needing what a crate of `rust-common/` has takes it from there, never writes it again beside it; what the crate lacks is added to it.

| crate | what | its python counterpart |
| --- | --- | --- |
| `dmt-base` | `error` (the codes: -1 invalid, -2 not found, -3 conflict, -4 refused, -5 external; and data), `value`, `guid`, `yaml`; `yaml_dump` and `json_text`: a file written with the very text python gives it (PyYAML's `safe_dump` with the options of `fileio.yaml_dump`, `json.dumps`; `yaml_dump_block`: as `plan_compare.dump_text`); `difflib`: python's `SequenceMatcher` without junk | `dmt/core/error.py`, parts of `dmt/util/` (`fileio.py`), `difflib` |
| `dmt-logic` | logic expressions | `dmt/logic/` |
| `dmt-etl` | operators, comparisons, row filters | `dmt/etl/` (`etl_op.yaml` declares the operators: both read it) |
| `dmt-driver` | the driver of the Dataverse Web API, sign-in (none, bearer, basic, NTLM, an app of Entra ID, a person's account), throughput; a local database of the app read in the process (`local.rs`: the method `local`, what the examples and the tests check against) | `dmt/driver/` (`webapi.py`, `local.py`; python has more: FetchXML paging, writing) |
| `dmt-pack` | a locked pack checked; a pack written (`write.rs`: pack.yaml, its entries, lock.yaml) | `dmt/pack/` (`pack_container.py`) |
| `dmt-check` | the input format `dmt.check-input/1`, a plan file read and chosen, compiled, an action run | `dmt/check_input/input_format.py`, `dmt/check/`, `dmt/plan/` |

These six were the core of the Migration check execution tool, moved out unchanged (2026-12-13): its 63 tests and its comparisons with python (`rust-check-exec/tests/reference_test.py`, `format_test.py`, `ntlm_test.py`) pass as before.

**Where the shared parts of the backend go**: what every tool of the app stands on is `rust-core/` (one crate, `dmt-core`, until a part of it is used by a program that is not the app, such as the Migration check execution tool: then that part moves to `rust-common/`).

<a id="the-rust-version-of-the-app"></a>

## The Rust version of the app

<a id="where-each-part-goes"></a>

### Where each part goes

| python | Rust |
| --- | --- |
| `dmt/api/registry.py`, `transport.py`, `cli.py` | `rust-core/src/api.rs` (the registry, built), `rust-backend/` (the transports) |
| `dmt/core/` (project, workspace object, resources, isolation of data folders, app config, the lease, ui state, config), `dmt/schema/` (the objects of react-doc's files, the object of a database), `dmt/file/`, `dmt/pack/` beyond the lock, `dmt/util/` (fileio, ids, rank, excel, export_file, yaml_text), `dmt/run/` (the engine of runs: journal, lock, detached process, report files), `dmt/docpage/`, `dmt/example/`, `dmt/local/` (the local database, the mock Web API), `dmt/plugins/` | `rust-core/` (modules of its own; a crate of `rust-common/` when another program needs it) |
| `dmt/mig/`, `dmt/plan/` (what every plan shares; the migration plan), `dmt/scope/`, `dmt/suggest/`; `api_mig`, `api_resource`, `api_scope`, `api_canvas`, `api_pool`, `api_project`, `api_config`, `api_file`, `api_message`, `api_pack`, `api_tutorial` | `rust-migration/` (the tool's own); the apis every tool has (project, config, files, packs, messages, resources) in `rust-core/` |
| `dmt/check/`; `api_check` | `rust-check/`, on `rust-common/check` |
| `dmt/check_input/`; `api_check_input` | `rust-check-input/`, its format from `rust-common/check` |
| `dmt/sql2fetchxml/`; `api_sql2fetchxml` | `rust-sql2fetchxml/` |
| `app/electron/` (`main.js`, `preload.js`, `data-dir.js`, `app-target.js`) | `rust-app/src-tauri/` |
| `app/frontend/` | **unchanged**: the same pages for both windows |

A tool crate offers its apis by `api_register(&mut Registry)`; `rust-backend` (`registry()`) adds every tool's. An api is a function `fn(&ApiContext, &Value) -> Result<Value>` registered under **the name the python tool gives it**.

## The rules of the port

1. **The pages cannot tell the two apart.** The same api names, the same parameters, the same answers (`{ code, message, data }`, the same codes, the same keys of `data`, the same order of lists), the same http transport (`POST /api/{name}`, `X-Dmt-Token`, `GET /health`, `GET /tutorial/{path}`: `dmt/api/transport.py`). A difference in a message's words is allowed only where the pages show it as it is.
2. **The files are the same.** The Rust version reads and writes a workspace the python tool made, and the other way round, at any moment: what python keeps as items of frontend objects is written **through react-doc's Rust core** (`react-doc-core`, the checkout `../react-doc-core-rust/`, its api: `@react-doc-apps/react-doc-core-rust/doc/core_embed.md`; already a dependency of `rust-core`), **never by hand**; the config object through its `AppConfig`; the files of the run data, secrets, packs and resource files exactly as python writes them. What react-doc-core lacks is added there (its own rules: `@react-doc-apps/react-doc-core-rust/AGENTS.md`), not worked around here.
3. **Python is the reference until a tool is delivered in Rust.** A part ported behaves as the python part does, proven by tests (below); until the Rust version replaces the delivered app, a change to a ported part is made in both, as the Migration check execution tool and the Migration check are kept today.
4. **The principles of the tool hold** (`doc/dmt_core_principle.md`), and the documents of each part (`dmt_core_*.md`, `dmt_impl_*.md`, `chk_impl*.md`, `s2f_impl*.md`) describe the Rust part as well as the python one: they say *what*, the code says *how*. A document naming a python file gets the Rust one beside it once it is ported.
5. **Names**: the words of the python code and of the documents, the principal first (`plan_compile`, `item_text_write`), as the Rust code of the repository already does. One error type (`dmt_base::error::Error`, `Result`), never a second.
6. **Nothing of python or Electron is removed, and nothing of them is changed but what the port needs** (a switch to start the Rust backend, an adapter letting the python tests call it): they are the product until the Rust version replaces them, and other work goes on in them meanwhile.

<a id="passing-on"></a>

## Passing on: the app whole at every step

**`dmt serve` of `rust-backend` answers what the Rust registry has and passes every other call to a python backend it starts beside itself** (`python -m dmt serve` on a free port of 127.0.0.1, with a token of its own, as `app/electron/main.js` starts one), and answers what python answered unchanged. An api moves from python to Rust by being registered; nothing else changes. So:

- the Electron app runs over the Rust backend: its main process starts `dmt serve` of Rust instead of python when told so (`DMT_BACKEND=rust`; the executable: `DMT_RUST_BACKEND`, else the newest of `target/release`, `target/debug`), and the pages see one backend;
- the Rust window runs the same serve in its own process ([The window](#the-window));
- when python answers nothing any more, it is no longer started, and the delivered Rust app needs no python.

```text
rust-backend/src/http.rs     HTTP/1.1 as the backend speaks it: a thread a connection, its requests one after the
                             other; a request sent to python, a connection of its own, no time limit
rust-backend/src/python.rs   the python of the machine (DMT_PYTHON; else the one remembered in {data}/app-state.json,
                             python: the very value the Electron app keeps; else py -3, python, python3, asked side
                             by side), python -m dmt serve started with it (PYTHONPATH the package's folder:
                             DMT_BACKEND_DIR, else resources/backend beside the executable, else backend/ of the
                             checkout); a delivered build's DMT_VIEWER_DIR, DMT_YAML_RUNNER said from resources/
rust-backend/src/serve.rs    dmt serve: OPTIONS, GET /health and /tutorial/… (passed on), POST /api/{name} (token,
                             body and parameters checked as python checks them, then the registry or python), any
                             other method refused as python refuses it. Python is started first; ready when it is
```

What python answers is given back as it came (its status, its body, its type), so a refusal of python is a refusal of the serve. A python that died is said (`-5`, the app to be started again), never waited on.

**Two processes on one data folder are one window to the lease** (settled 2026-12-13, before any api that writes was ported). The Rust serve registers its window in `{data}/instance/` and beats it (`rust-core/src/app_instance.rs`, the files of `dmt/core/app_instance.py`, byte for byte), answers `instance/state` and `instance/take`, and asks the lease before every write of react-doc's files (the guard of react-doc's core: `write_guard_install`, the workspace of the call said by the registry). It starts python with its id, `DMT_INSTANCE_ID`, and its process, `DMT_INSTANCE_PID`: python registers nothing, takes that id for every write it asks the lease for, and ends when that process is gone, however it went (`_parent_watch`, every 2 s); the registration of a Rust backend killed turns stale like any other.

**A call sees what was written before it, by whichever process**: python looks at the objects it keeps read again at the start of every api call (`call_begin` of `dmt/core/workspace_object.py`, from `api_call`), so what Rust wrote is read by the next call python answers, and Rust reads what it needs from the files at each call.

**A run of an execution is one engine's, whichever began it** (`rust-core/src/run/`, the files of `dmt/run/`, event for event): the journal, the lock of the run and a request to it are python's files, so a run python began and that failed or was killed is gone on with by Rust, and the other way round; while one runs, the other refuses a second run as python refuses it (`it runs already`). **A run of its own process** (`check/exec/run`, detached by default) is the executable running the serve started again with `--dmt-run check-exec run {id} --project {root}` (`run_command` of rust-backend: the command line `dmt` and the window both take it first), with no window, a session of its own (`detached_spawn` of `rust-core/src/process.rs`), what it does printed into `run.log` as python's run prints it. **An execution is run by Rust only through what Rust reaches**: a local database, or the Web API with a sign-in the workspace keeps (none, a token, a user and password, NTLM, an app of Entra ID); a connection of another method, or a person's account (whose tokens python keeps), is passed on and python runs it.

<a id="tests-held-to-python"></a>

## Tests: held to python

- **The python tests are the reference.** 30 of the 41 files of `backend/tests/` call apis by their names (`dmt.api.registry.api_call`). **An adapter makes them call a backend over http** (`backend/tests/backend_http.py`, installed by `tests/__init__.py`): `api_call` of the tests forwards, `ApiContext(root)` becoming the parameter `project`, the rest unchanged, so the same test runs against python and against the Rust `serve`:

  ```text
  DMT_TEST_BACKEND=rust      the Rust dmt serve (target/debug/dmt: cargo build -p dmt-backend; DMT_TEST_RUST_BACKEND),
                             started by the adapter with the tests' own python for what it passes on
  DMT_TEST_BACKEND=python    python's dmt serve, started the same way: the adapter held to the reference
  DMT_TEST_BACKEND=http://…  a backend started by whoever runs them (DMT_TEST_TOKEN); their environment not followed
  ```

  A backend the adapter starts serves one environment (the variables `DMT_*` when a call is made): a test naming its own data folder is answered by a backend of that folder, the last three kept. After each call, what the tests' own process keeps read is looked at again (`call_begin`).
- **A test that reaches into python itself between its calls** (a function of the tool patched, a plugin declared in its process, a local database changed in its memory) is marked `@in_process` (`tests/backend_http.py`): its calls stay in its process whatever the backend. Marked: `test_plugin` (`PluginCase`), `test_option_set_excel` (`scan` and three tests), `test_er_diagram_html` (`choice_scan`), `test_plugin_table_compare` (one test), `test_resource` (one test of `TestCanvas`). What they test is written again in Rust beside the part when it is ported.
- **Where Rust answers itself, one story told to both**: `tests.test_rust_parity` runs the same calls on two copies of one workspace, python in its process and the Rust serve, and holds every answer and every file left (the data of each item, its versions and their notes, the secrets) the same, times and the ids each made itself put aside. A part ported gets its story there. The migration check: an execution made by python run by each (`TestCheckExecution`: rows found by id, by a key, by expressions of and, or and not, lookups by name, conditions of both sides, a set of rows with a row gone, a row count; the journal event for event, the prepare files, the index of every target and the outcome of every row byte for byte, every receipt, list of outcomes and report), a run python began and failed gone on with by each, a run of Rust's own process (`TestCheckExecutionGoneOn`), the two databases reached through the mock Web API with a token kept as a secret (`TestCheckExecutionWebApi`); what each process makes its own put aside: the id of the run, the process, and how many requests its driver made (Rust reads a local database a page in one request where python asks a row at a time).
- **The transport itself**: `tests.test_transport` (`TestRustServe`) holds the Rust serve to python's answers (every refusal, the preflight, the list of apis), and checks that the two processes are one window and that python ends with the Rust one; skipped when the Rust backend is not built.
- **Every Rust part has its own tests** (`cargo test --workspace`), what is pure first.
- **A comparison where the two can part**: one input run by both, every result the same, as `rust-check-exec/tests/reference_test.py` does for a check. The files written are compared too, ids and times put aside.
- **What only shows on Windows is looked at on Windows** (screens of several scalings, WebView2, the content security policy of the built pages, file dialogs): the exe built on macOS (`cargo xwin`), run on a Windows test machine in its desktop session, its pages driven from the build machine over WebView2's debugging port (`rust-check-exec/`, `@rust-apps/screen-utils/main/doc/scap_impl_build.md#looking-at-the-windows-build`).

<a id="the-backend"></a><a id="the-window"></a>

## The window

`rust-app/src-tauri/`: Tauri over the pages of `app/frontend` (built: `frontendDist` `../../app/frontend/dist`, inside the executable with the feature `tauri/custom-protocol`; developed: `devUrl` 45310, the renderer of `npm run dev:frontend` in `app/`: `launch-dev dmt-rust`). **The pages are not changed for it**: what Electron's preload gives them is given by a script the window puts before the pages' own (`src/page-script.js`), over the window's commands (`src/main.rs`), with the same functions and answers:

```text
window.dmtApp        platform, target, backend, status, onStatus, ready, folderPick, fileOpenPick, fileSavePick,
                     pathOpen, pathOfFile, onWindowBounds, onFlush                  (app/electron/preload.js)
commands             dmt_backend, dmt_status, dmt_ready, dmt_flushed, dmt_window, dmt_folder_pick,
                     dmt_file_open_pick, dmt_file_save_pick, dmt_path_open: { code, message, data }
told to the page     window.__dmtAppEvent(name, value): status, window-bounds, flush, window-state
```

- **The backend is `dmt serve` run in the window's process** ([Passing on](#passing-on)), started as the window starts; `backend()` answers its address and token once it is ready, a failure of its start the message (asked again, it is started again). Calling the registry in process instead comes when nothing is passed to python.
- **The build target** is found by the name of the executable, as `app/electron/app-target.js` finds it (`--target=`, `DMT_TARGET` first; `src/target.rs`, the targets read into the executable from `app/app-target.yaml`); every target is a copy of one executable ([dmt_impl_build.md](dmt_impl_build.md#the-rust-version)), and its windows show its icon (`build.rs` reads every target's icon in) and its name.
- **The data folder** is found as `app/electron/data-dir.js` finds it (`DMT_DATA_DIR`; the checkout's `data/`; delivered on Windows `{exe dir}/../data`, the folder the Electron builds beside it use).
- **The small window of the start** (`frontend/splash.html`) stands alone until the page says it is ready (`ready()`, or 30 s); closed before that, it ends the app. **The main window** is made hidden behind it, at the size and place the page kept (`ui-state.json`, when on a screen), maximized when it was; its bounds are told to the page 300 ms after the last change; closing asks the page to write what it has not (`flush`, 1.5 s at most).
- **The title line is Electron's**: no title bar of the system; the header line of the page drags the window (`-webkit-app-region: drag`, which WebView2 honours itself, wry turning its non-client regions on; where a press in such a part reaches the page, an older WebView2 or WebKit of macOS, the script moves the window); on Windows and Linux the buttons of the window (minimize, maximize or restore, close) are drawn over the right end of the header line, in the room it leaves there (`PAD_RIGHT` of `view/window-chrome.js`), 46 × 40 each, in the colors of `titleBarOverlay` of `app/electron/main.js` (`#ebebeb` / `#0d0d0d` and their symbols, the red of close), dimmed while the window is not active; on macOS the system's buttons stand at the left end (`TitleBarStyle::Overlay`).
- **A window a page opens** (`window.open`): one it draws into (`about:blank`: a C# program) and a page of this machine (the tutorial on its own) open as windows; any other address in the browser of the system (the sign-in of Microsoft among them).
- **A dropped file** is read by its content, as in a browser (`pathOfFile` answers `''`); what is left of the window: [dmt_impl_TODO.md](dmt_impl_TODO.md#the-rust-version).
- Known from the other Tauri apps here: **Tauri adds a nonce to the content security policy and MUI's styles are refused: keep `dangerousDisableAssetCspModification: ["style-src"]`** (and `'unsafe-eval'`: the MDX of the diagrams is compiled in the page); on Windows a window hidden or shown fades unless told not to (`@rust-apps/screen-utils/main/core/src/capture/win.rs`, `window_plain`); macOS draws the pages in WebKit, Windows in Chromium (WebView2): look at both.

## What is harder than it looks

| part | why |
| --- | --- |
| YAML a person edits (`dmt/util/yaml_text.py`) | python runs react-doc's YAML utilities (TypeScript) through a runner of node, which Electron carries; a Tauri app has no node. The utilities are written again in Rust (held to react-doc's tests of them) or the file falls back to a dump, as python does without the runner, saying why |
| pictures in Excel (`dmt/util/excel_drawing.py`) | shapes written as DrawingML into the workbook openpyxl saved; `rust_xlsxwriter` draws no such shapes either: the same XML written into the zip after it |
| the engine of runs (`dmt/run/`) | a run is a process of its own (no window on Windows), its state a function of its journal, killed at any instant and taken up again; the Rust engine keeps the same journal and lock files, so a run begun by python is taken up by Rust (built: `rust-core/src/run/`, held to python by the stories of the check) |
| the local database (`dmt/local/`) | SQLite (`rusqlite`, bundled) and the mock Web API the examples and the tests run against; the Migration check execution tool has a smaller mock of its own (`rust-check-exec/core/src/demo/server.rs`). Read and written (a migration's records, with what Dataverse checks of a write): `rust-common/driver/src/local.rs`, `write.rs`; the examples made, and the mock: step 7 |
| the example builder (`dmt/example/`) | a module per type of example, loaded by name: a table of builders in Rust |
| tsql2csharp, tsql2javascript | their tests compile and run what they write (dotnet, node): kept as they are, run against the Rust writer |
| the doc page of a workspace (`dmt/docpage/`) | `react-doc dev` is node: it stays a process the backend starts, until react-doc's own Rust core serves doc pages |
| YAML read | python reads YAML 1.1 (PyYAML), Rust YAML 1.2 (serde_yaml): a plain `1e3`, `0o7` written by a person is a text to python and a number to Rust. What the tools write is quoted where the two would differ (`yaml_dump`); a file a person wrote may not be |

## The order of the work

Each step leaves the app working whole (Electron over the Rust backend, python answering the rest), with every test passing. **The status of each step is kept here**, in the table at the end.

1. **`dmt serve` and passing on** (`rust-backend`): the http transport as python's, python started beside it and every call it does not answer passed to it; the lease of the two settled; Electron started over it (`DMT_BACKEND=rust`); the adapter of the python tests. From here on, every port is a set of apis moved.
2. **The core** (`rust-core`): the project, the workspace object on react-doc-core, resources and their secrets, data folders and their isolation, the app config, ui state, the lease; then the apis every tool has (`project/*`, `config/*`, the base resources, messages). What covers every kind of every tool moves with the tools, as each is ported, since it names their kinds: the graph of a workspace (`project/graph`), renaming by path (`resource/rename`), the list of data folders and the examples (`data/folder/list`, `example/*`), files and packs (`file/*`, `pack/*`).
3. **The migration check** (`rust-check`), on `rust-common/check` and the engine of runs (`dmt/run/` ported into `rust-core`): from then on **one writing of what a check action means**, used by the check of the app and by the Migration check execution tool; `reference_test.py` then holds the python check of the app to Rust until python is gone. Its executions first (the engine, their runs, what they found: what a check action means and where the rows are read), then its plans: resolving a plan reads the tables of databases as read, their scopes and the table maps of a migration plan, so the plans bring that much of the readings, the scopes and the migration plans with them, the rest staying with step 6.
4. **SQL to FetchXML** (`rust-sql2fetchxml`): self-contained, ~7 000 lines with many tests (`test_sql2fetchxml*`, `test_tsql2csharp`, `test_tsql2javascript`).
5. **Migration check input** (`rust-check-input`): its format is in `rust-common/check` already; its workspace, versioned plans, packs, workbooks.
6. **The migration** (`rust-migration`): plans, executions on the engine of runs, scopes, suggestions, readings of databases, canvases, pools.
7. **The rest**: plugins, the example builder, the local database and the mock Web API, Excel and the files a person downloads, the tutorial, the doc page.
8. **The window** (`rust-app`): may start any time after step 1, as it runs over the same backend; delivered for trial beside the Electron builds while python answers what Rust does not (`rust/` on the test machine, `launch-dev dmt-win rust`: [dmt_impl_build.md](dmt_impl_build.md#the-rust-version)), in place of them once python answers nothing.

## Running and testing

```sh
export PATH="$HOME/.cargo/bin:$PATH"          # rustup puts cargo there; it may not be on the PATH
cargo check --workspace                       # from the root of the repository, or any folder in it
cargo test --workspace
cargo run -p dmt-backend --bin dmt -- list     # the apis the Rust version answers
cargo run -p dmt-backend --bin dmt -- serve --port 45300 --token T              # the backend, as python's dmt serve
cargo xwin check --workspace --target x86_64-pc-windows-msvc    # it builds for Windows
cd backend && python3 -m unittest discover -s tests -t .        # python, the reference
cd backend && DMT_TEST_BACKEND=rust python3 -m unittest discover -s tests -t .  # the same tests through the Rust serve
python3 rust-check-exec/tests/reference_test.py                 # a check run by python and by Rust
DMT_BACKEND=rust npm run dev                                    # (in app/) Electron over the Rust backend
launch-dev dmt-rust                                             # the Rust window over the renderer of vite
node rust-app/script-build/run-build.js win                     # what is delivered (launch-dev dmt-win rust sends it)
```

## Status

| part | state |
| --- | --- |
| `rust-common/` (base, logic, etl, driver, pack, check) | moved out of the Migration check execution tool, used by it; tested |
| `rust-core`: the api registry | built, tested: the parameters checked as python checks them; `pass_on` (a case an api has not written yet is answered by python) |
| `rust-backend`: `registry()`, `dmt call`, `dmt list` | built |
| `rust-backend`: `dmt serve`, passing on, the lease of the two, the adapter of the python tests | built (step 1, 2026-12-13): the python tests pass through it (the marked ones in their own process); Electron runs over it (`DMT_BACKEND=rust`) |
| `rust-core`: the data folder (step 2, first part) | answered in Rust: `config/*` (`config.rs`), `ui-state/*` (`ui_state.rs`), `instance/*` (`app_instance.rs`: the Rust backend registers the window), `home/get`, `home/workspace` (a new workspace passed on), `project/get`, `update`, `recent/list`, `open`, `forget` (`project.rs`); files written as python writes them (dmt-base `yaml_dump`, `json_text`: PyYAML's and `json.dumps`'s text, held to PyYAML by its tests) |
| `rust-core`: the workspace object and the resources (step 2, second part) | the workspace object read and written on react-doc's Rust core (`workspace.rs`: its data folders, an item placed and its versions worded as python does, a write passed on into a file opened as External), isolation (`isolation.rs`: the kinds Rust writes declared there), ranks and the order of a list (`rank.rs`), connections, pools and secrets (`resource.rs`): `connection/method/list`, `list`, `get`, `create`, `update`, `move`, `secret/set`, `remove`; `pool/list`, `get`, `create`, `update`, `remove`, `account/add`. Held to python by `tests.test_rust_parity` (one story told to both, every answer and every file the same) |
| `rust-core`: databases, messages, the config of a workspace (step 2, third part) | `database/list`, `get`, `create`, `update`, `bind`, `move`, `remove`, `connection/add`, `connection/remove` (a database answers the summaries of its readings the entry keeps; its scans, canvases and readings are `rust-migration`'s since step 6; passed on: a database made with an API system named); `message/list`, `note`, `stat`, `clear` (`message.rs`); `app-config/get`, `set`, `layer/create`, `layer/update` (`app_config.rs`, the stack of react-doc's Rust core). Each held to python by its story in `tests.test_rust_parity` |
| `rust-core`: the resource graph, renaming by path, data folders, what reaches a database, the message actions (step 7, first part) | answered in Rust: `project/graph` (rust-migration `graph.rs`: what every tool on databases stands on, `base_graph`, and the migration's), `check/graph` (rust-check `graph.rs`, on `base_graph`), the reports read from files as nodes (rust-core `run/report_file.rs`), `resource/rename` (`rename.rs`: the kinds of the core here, a tool's paths by the tool), `data/folder/list`, `example/list` (`data_folder.rs`: the instances found by their folders, records and files; the files opened as External from their registry), `api/system/list`, `connection/test`, `connection/signin/start`, `poll`, `connection/environment/list` (`api_reach.rs`; rust-common `driver/auth.rs`: the environments an account sees, the newest refresh token kept in the workspace), `message/send`, `message/action/list` (`message.rs` declares every action in python's order), `etl/op/list`, `etl/step/apply` (rust-check, the declaration read from `etl_op.yaml`), and the first `database/get` makes the canvas of option sets listed before (rust-migration). What the core does that names the tools above it is given it by each tool as its apis are registered (`hook.rs`: renaming its paths, the message actions it does, the canvas of option sets adopted). Held to python by `TestGraphAndRename` (a workspace holding an example instance drawn as resource graphs, its folders listed, every kind renamed, messages sent: nothing passed on but a thing of a plugin renamed) and by `test_signin`, `test_message`, `test_data_folder` run through the Rust backend. Passed on (python's): a thing of a plugin renamed, the message actions of the exports (Excel, the ER diagram), `api/list`, `tutorial/find`, the example builder, files and packs |
| `rust-core`: the engine of runs (step 3, first part) | `run/`: an instance's journal, lock and state (`instance.rs`, `journal.rs`), the engine (`engine.rs`: steps and tasks side by side, tried again, given back, a gate of the steps of every run, pause and stop by `control.json`), workers (`worker.rs`: hired, their health asked and asked again), what the runs did (`run_log.rs`); a run of its own process (`--dmt-run`); `hash_data` as python's (`fileio.rs`) |
| `rust-check`: the check executions (step 3, first part) | answered in Rust: `check/exec/list`, `get`, `update`, `run` (in the call or its own process), `pause`, `frozen`, `receipt`, `outcome/list`, `report`, `remove`, `check/action/kind/list`: an execution run on the engine of rust-core, every action by rust-common/check (`spec.rs`: an action as its plan froze it read as `ActionSpec`; `exec.rs`; `receipt.rs`; `teller.rs`); its rows written in the order python writes them (rust-common/check `batch_run` hands them on so); its databases read through `rust-common/driver` (a local database, the Web API); passed on: a run through a connection Rust does not reach. A report as a file (step 3, third part): `check/exec/export` (a pack of one written as python writes it: dmt-pack `write.rs`, rust-core `file_pack.rs`, `export_file.rs`, `run/report_file.rs`; held to python by the files inside the packs), `export/size`, `check/report/list`, `get`, `plan`, `exec`, `receipt`, `outcome/list`, `remove` (`report.rs`: a report imported, or opened as External by python). The graph since step 7 (`graph.rs`). Python's: the input packs |
| `rust-check`: the check plans (step 3, second part) | answered in Rust: `check/plan/list`, `get`, `create`, `update`, `save`, `discard`, `remove`, `move`, `version/list`, `version/checkout`, `version/alias/set`, `version/compare` (two versions compared, answer for answer: rust-core `doc_diff.rs`, `plan/compare.rs`), `param/set`, `param/remove`, `action/add` (written whole, or a pair of tables with its rules proposed from the names: rust-core `suggest.rs`, difflib's likeness as python's), `action/get`, `set`, `remove`, `table/list`, `get`, `add`, `set`, `column/set`, `column/remove`, `version/add`, `use`, `remove`, `choice/copy`, `get`, `propose`, `set`, `remove`, `depend/rebind`, `accept`, `drop`, `action/run` and `check/action/run` (an action run as the function it is, nothing kept: `run.rs`; rust-common/check `BatchEnv.row_max` for the first rows alone), `check/exec/create` (the plan frozen: `plan_freeze`) and `check/exec/derive` (`derive.rs`). Its parts: `plan.rs` (the document, resolved, described, frozen), `resolve.rs` (on rust-core `plan/resolve.rs`), `rule.rs` (the rules compiled, proposed), `action.rs`, `depend.rs`, `tables.rs`, `rowset.rs`; rust-core `plan/` (a document in versions, its tables, tables taken into it, what it depends on, option set mappings, resolving), `schema.rs` (the active reading of a database), `suggest.rs`. Since step 6, with the migration plans in Rust: `check/plan/localize`, `table-map/list`, `action/inline`, `choice/import`, a plan given a migration plan (its table maps read as saved: `resolve.rs` `MigSaved`; the tables it holds known of its databases: rust-core `TableResolver.elsewhere`), a plan narrowed by scopes or holding scopes of its own (rust-core `plan/resolve.rs` reads what is of concern by `scope.rs`). Passed on whole, before anything is written: a plan of the format before it held its tables, one kept in a file opened as External. Python's still: `check/graph` (the graph of the core, its canvases and scopes), `check/input/*` (packs) |
| `rust-sql2fetchxml`: the translation and the conversions (step 4, first part) | answered in Rust: `sql2fetchxml/translate`, `example/list`, `runtime/list`, `tsql2csharp/convert`, `export`, `zip`, `tsql2javascript/convert`, `export`, `zip`. Its parts: `parse.rs` (a SELECT read into a tree, the nodes JSON values as python's dicts are, offsets in characters), `translate.rs` (the FetchXML of a statement, problem for problem), `batch.rs` (a T-SQL batch resolved down to its statement), `plan/` (the reads and the steps: `mod`, `block`, `source`, `expr`, `read`, `step`; what python holds by identity kept in lists and named by its place), `convert.rs` (the pipeline, the options, the plan as the app draws it), `csharp.rs`, `javascript.rs` (the files of the programs), `resource.rs` (the examples and the templates of python's tool carried in the executable by `build.rs`). Held to python by `TestSql2FetchXmlTranslate` and `TestSql2FetchXmlConvert` (every text of the tests of the tool, the examples, each cut short or a word taken out: the same answer, every file of a program the same) and by `test_tsql2csharp`, `test_tsql2javascript` run through the Rust backend. |
| `rust-sql2fetchxml`: the queries kept, the T-SQL texts, the graph (step 4, second part) | answered in Rust: `sql2fetchxml/query/list`, `get`, `create`, `update`, `remove`, `query/version/list`, `query/head/set`, `query/version/remove`, `group/create`, `update`, `remove`, `tree/move`, `tsql/list`, `get`, `create`, `update`, `save`, `head/set`, `version/remove`, `remove`, `from-query`, `sql2fetchxml/graph`: every api of the tool. `store.rs` keeps them in the frontend object `db-migration.sql2fetchxml` through react-doc's Rust core, as python's `query_store.py` and `tsql_store.py` do (the same entry, items, versions and notes; a text saved in place on its head as python saves it; the rules of the head and of removing a version said in python's words before the core is asked), `graph.rs` draws them as `resource_graph.py`. Held to python by `TestSql2FetchXmlStore` (a story from nothing kept: queries of each target, their versions, groups of each place, the trees put in order, T-SQL texts saved in place and as versions, queries bound and let go, the graph; every answer and the frontend object left the same, the ids of the object, its items and versions said by the order each side made them) and `TestSql2FetchXmlStoreKept` (what python kept before, a group of before groups said their place among it, read and changed by Rust), and by `test_sql2fetchxml*` run through the Rust backend. Renaming by path (`resource/rename`) of a query, a text or a group: since step 7, the tool giving the core its paths |
| `rust-check-input`: Migration check input (step 5) | answered in Rust: `check-input/workspace` (the workspace made the first time is passed on: its doc page is react-doc's), `format`, `resource/list`, `get`, `create`, `update`, `duplicate`, `remove`, `move`, `versioned-plan/version/list`, `get`, `save`, `alias/set`, `compare`, `versioned-plan/action/get`, `create`, `update`, `remove`, `order`, `take`, `copy-out`, `pack/select`, `export`, `download`, `inspect`, `import`, `table/search`, `take`, `referred`, `rule/propose`, `choice/take`. Its parts: `home.rs` (the input workspace and its role), `store.rs` (a file of the format a resource, `rank.yaml` their order, names following where others name them), `version.rs` (a versioned plan an item of the workspace object, its history linear; versions compared by rust-core `plan/compare.rs`), `problem.rs`, `pack.rs` (packs of the resources of the tool: chosen, written, locked, read, said against the workspace, taken in), `table.rs` (tables of the databases as read; rules proposed by rust-check `rule_list_propose`); the format itself is rust-common/check `format.rs`, which now reads a scope whole and says names and references as python does. Held to python by `TestCheckInput` (a story of every resource kind, versioned plans and their actions and versions, packs written, inspected and taken in every way, tables taken: every answer, every resource file and every version the same; run once more with a python behind the serve writing down what is passed on to it: nothing), by a scratch fuzz of the format (100 000 resources mutated at random: the same form, refusal, references, problems and summary; python alone crashes on an unhashable value), and by `test_check_input*`, `test_pack` run through the Rust backend. Passed on (python's): `check-input/graph` and `entry/tree` (they hold the core's base resources and the plugins), `excel/export`, `download`, a pack carrying a base resource or a thing of a plugin, a resource file of a version before packs, a file whose YAML does not read, a table read from the database itself |
| `rust-migration`: the migration (step 6) | answered in Rust, every api of `api_mig`, `api_canvas`, `api_scope`: what was read of a database and its canvases (`reading.rs`: `database/table/*`, `choice/*`, `item/*`, `canvas/*`), the scans and reading a database now (`scan.rs` on rust-common `driver/schema.rs`, a local database or the Web API, its tables read by workers in order: `database/action/list`, `run`, `progress`, a canvas made with tables, given tables, read again, a table read live), scopes (rust-core `scope.rs`, shared with the check: `scope/*`), suggestions and migration orders (rust-core `suggest.rs`, `order.rs`: `suggest/*` over a database or a plan's parameter, `database/order/*`), the migration plans (`plan.rs`, `plan_map.rs`, `map.rs` the table maps, `resolve.rs` `MapResolver`, `compile.rs` operator nodes, actions and groups; the work on the tables of any plan written once in rust-core `plan/tables.rs` over `PlanUsers`, used by the check too: `mig-plan/*`), the executions on the engine of runs (`exec.rs`, `handler.rs` the ten kinds of action, rust-common `driver/write.rs` records written through the Web API in $batch requests or into a local database with what Dataverse checks, `report.rs`: `mig-exec/*`, `mig-report/*`, a run of its own process `--dmt-run mig-exec run`), the diagrams (`diagram.rs`: `diagram/*`). A database is reached through rust-core `connect.rs` (moved there from the check). Held to python by `TestCanvasReading`, `TestScope`, `TestSuggestAndOrder`, `TestScan` and `TestScanWebApi`, `TestMigPlan` (a plan made, decided, its maps, tables, mappings, dependencies, parameters, versions; check plans given it, suggestions over a plan's parameter), `TestMigExec` and `TestMigExecWebApi` (an execution made, bound, run by each in a scope and whole into its own databases: every answer, every file and the run folders, journal, outcomes and id maps, byte for byte), `TestDiagram`; each run once more with a python behind the serve writing down what is passed on to it: nothing. Passed on (python's): a scope imported from a file (`scope/import` of a pack), a doc page offering its frontend objects to a diagram source, a plan kept in a file opened as External, a connection of another method |
| `rust-app` | the window: `window.dmtApp` as Electron's preload, the small window of the start, the title line as Electron's, the build targets, the data folder, the window kept; built for Windows and delivered into `rust/` (`launch-dev dmt-win rust`); what is left: [dmt_impl_TODO.md](dmt_impl_TODO.md#the-rust-version) |
