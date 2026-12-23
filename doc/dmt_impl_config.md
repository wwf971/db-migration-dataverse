<!-- The configuration of the machine: the settings a person chooses (config.yaml), and the shape the app was left in (ui-state.json); several windows on one data folder, one of them writing; a config folder beside an executable, putting a tool into a special mode at launch (the mechanism; the Migration check execution tool has it first). The semantic config of a workspace: dmt_core_config.md. Parent document: dmt_impl.md -->

# Application Configuration

The configuration layer keeps, in the data folder, what belongs to the machine and not to a workspace. **What the app is set to about what it does** (whether the example is shown, the defaults of a plan) is not here: it is the semantic config of a workspace, a frontend object of stacked layers ([dmt_core_config.md](dmt_core_config.md)). This layer has two parts, alike in how they are declared and different in who writes them:

| | **settings** | **remembered state** |
| --- | --- | --- |
| what | choices a person makes: trust Windows certificates, where react-doc is | the shape the app was left in: the size of its window and panes, what is folded, the widths of table columns, the modes chosen |
| file | `config.yaml` | `ui-state.json`, per build target |
| written by | a person (or `config/update`) | the app, as it is used |
| declared in | `backend/dmt/core/config_setting.yaml` | `backend/dmt/core/ui_state_entry.yaml` |
| what the declaration lacks | an error: the file is refused | **stale**: never used, said, removed on purpose ([Stale entries](#stale-entries)) |
| sections below | [The settings, declared once](#the-settings-declared-once) … [Reading and writing](#reading-and-writing) | [Remembered state](#remembered-state) |

## Settings

`dmt/core/config.py` is the configuration layer for settings shared by all projects and connections. It reads `config.yaml` in the data folder (`DMT_DATA_DIR`, otherwise `~/.config/dmt` for the backend CLI). The app sets this folder: source runs and builds inside the repository share `data/config.yaml` at the repository root, outside build output and excluded from Git. Distributed builds outside the checkout retain their standalone data location ([The data folder](dmt_impl_ui.md#the-data-folder)).

This is separate from a project's resources, Electron's remembered state, and react-doc's own configuration.

```yaml
network:
  trustWindowsCertificates: true
reactDoc:
  pathCandidateList: [../react-doc, ~/work/react-doc]
```

### The settings, declared once

What the file may hold is declared in one place, `backend/dmt/core/config_setting.yaml`: its sections, their settings, and the `type`, `default` and `description` of each. It has two readers, which check the file against that declaration the same way and fill in the defaults:

| reader | when | what it reads |
| --- | --- | --- |
| `dmt/core/config.py` (`config_get`, `config_update`); in Rust `rust-core/src/config.rs`, which answers `config/get` and `config/update` of the Rust backend ([dmt_impl_rust.md](dmt_impl_rust.md)) | the backend, at run time | every setting |
| `app/script-build/app-config.js` (`appConfigRead`) | the build of the app (`vite.config.mjs`), before any backend runs | every setting; the build uses `reactDoc` |

A type is one every reader checks (`TYPE_CHECK` in each, `type_check` in Rust): `boolean`, `text`, `path-list` (a list of non-empty folder paths), or `source-list` (a list of places: each a url, a folder or a file path). A new setting is a line in the declaration and a section of this document; a new type is a check in both readers. The build reads the data folder a run from the checkout uses (`DMT_DATA_DIR`, else `{repository}/data`); the backend CLI run on its own, without `DMT_DATA_DIR`, reads `~/.config/dmt`.

| setting | type | default |
| --- | --- | --- |
| `network.trustWindowsCertificates` | boolean | `false` ([Network trust](#network-trust)) |
| `reactDoc.pathCandidateList` | path-list | `[../react-doc, ../../react-doc]` ([Where react-doc is](#where-react-doc-is)) |
| `tutorial.sourceList` | source-list | `[http://localhost:45182, ../db-migration-doc-build]`: where the tutorial is, tried in order ([dmt_impl_tutorial.md](dmt_impl_tutorial.md#where-it-is)) |
| `tutorial.portal` | text | `tutorial`: the portal of its doc page shown, by its name ([dmt_impl_tutorial.md](dmt_impl_tutorial.md#where-it-is)) |
| `app.modeDefault` | text | `main`: the mode an executable holding tools of both modes opens in, `main` or `input` ([Modes](dmt_impl_ui.md#modes)); another word is taken as none said, and an executable of one mode has no choice |

### Network trust

`network.trustWindowsCertificates` is a boolean, defaulting to **false** when omitted. The example above explicitly opts this machine into Windows trust:

- **true**: on Windows, sign-in, environment discovery and Dataverse sessions use Windows-trusted certificate authorities through Python's default SSL context, including administrator-installed corporate/private CAs.
- **false**: use Requests' normal certificate bundle instead, without adding Windows trust.

Neither value disables certificate or hostname verification or accepts arbitrary untrusted/self-signed certificates. Other operating systems retain Requests' normal trust behavior. Explicit `REQUESTS_CA_BUNDLE` / `CURL_CA_BUNDLE` settings retain precedence in either mode; proxy selection is unchanged.

The transport reads the configuration when creating a session. Existing sessions retain their policy: **restart the app and any running CLI processes after changing network trust** to apply it everywhere.

### Where react-doc is

The app is built from react-doc's source (its diagrams: [The diagrams](dmt_impl_ui.md#the-diagrams)) and the backend runs react-doc's command line for the doc page of a project ([The doc page](dmt_impl_doc_page.md)). Both look for it the same way, the first that holds what they need:

1. `DMT_REACT_DOC`, when set;
2. each folder of `reactDoc.pathCandidateList`, in order: absolute, `~/…` from the home folder, or relative to the repository (the folder holding `app/` and `backend/`).

The default list covers a checkout beside the repository (`../react-doc`) and one beside the folder holding it (`../../react-doc`, for a repository kept as `{name}/main`), so both layouts the tool is developed in build with no setting. A list in the file replaces the default one. The build looks for `package/cloud-dev-vis`, the backend for `main/frontend/cli/doc-cli.js`, then for `react-doc` on the PATH; when nothing is found, the error names every folder tried.

### Reading and writing

The registry exposes both operations without requiring a project:

- `config/get {}` returns the effective configuration, including defaults.
- `config/update { patch: { network: { trustWindowsCertificates: false } } }` validates and merges the supplied keys, writes atomically through the file layer, and returns the effective configuration.

All transports expose these APIs; for example:

```sh
dmt call config/get
dmt call config/update '{"patch":{"network":{"trustWindowsCertificates":false}}}'
```

A missing or empty file uses defaults and is not created by a read. Unknown keys, non-mapping sections, malformed YAML, and non-boolean values (including `"false"`, `0`, and `null`) are reported as errors, never silently coerced. An invalid update leaves the existing file unchanged. The file contains settings only, never secrets or certificate contents.

## Remembered state

**The app is as the reader left it**: started again, its window has the size and the place it had, its panes the sizes they were dragged to, the side panel the kinds folded, a table the column widths given, the tool sql2fetchxml the translation mode chosen. Each build target ([Build targets](dmt_impl_build.md#build-targets)) has its own, in one file of the data folder (`dmt/core/ui_state.py`; in Rust `rust-core/src/ui_state.rs`, reading the same declaration):

```text
{data}/ui-state.json
  { format: dmt.ui-state/1,
    targetById: { db-migration-tool: { window: { x, y, width, height, isMaximized }, side.width: 300,
                                       table.width.plan: { name: 180 }, s2f.translateMode: manual … },
                  sql2fetchxml: { … } } }
```

It is kept in the data folder, not in the storage of the browser of the app, because there it is one file a person can see, the backend checks it against what the app declares, and it is found and cleaned like any other file of the tool. The browser keeps only what is not a shape: the language (the small window of the start reads it before any backend runs) and the statement written in sql2fetchxml with nothing kept (a draft).

### The list of valid entries

What the file may hold is declared once, in `backend/dmt/core/ui_state_entry.yaml`: each **entry** with its key, its type, its default and what it is. The backend checks every read and write against it; the renderer takes the defaults from it (`app/frontend/src/ui-state.js` bundles the file).

| type | a value | entries |
| --- | --- | --- |
| `window` | `{ x, y, width, height, isMaximized }`: the size when not maximized, at least 200 x 150 | `window` |
| `boolean` | `true`, `false` | `side.isShown` |
| `number` | a number within `min` and `max` | `side.width`, `s2f.problemHeight` |
| `ratio` | a part of the whole, between 0 and 1 | `s2f.textRatio` |
| `enum` | one of `valueList` | `overview.view`, `database.mode`, `s2f.translateMode` |
| `string-list` | texts | `side.foldedList` |
| `number-map` | names to numbers | `table.width.{id}` |
| `string-map` | names to texts | `database.readingChosen` (the version and the scope a scan result is shown with, by `{database}/{canvas}/…`) |
| `string-list-map` | names to lists of texts | `side.file.knownList` (the folders each file tree of the side panel showed last, by `{workspace id}:{kind path}`) |

A key with `{id}` stands for several entries, one per id of its `idList` (`table.width.{id}`: the tables that keep their column widths, by their `tableId`). A new entry is a line of the declaration; a part of the app that keeps something without one keeps it for that visit alone, and says so in the console.

### Stale entries

The app is redesigned: a pane goes, a table is renamed, a mode gets another value. What an earlier version wrote stays in the file. An entry is **stale** when

- its key is not declared (`layout.side`, written before the entry was named `side.width`), or is a `{id}` key whose id is not listed (`table.width.old-table`);
- its value is not of its type (`overview.view: tiles`, a width below its least);
- it is of a build target the app no longer has (everything of `sql-fetchxml`, before it was named `sql2fetchxml`).

| | |
| --- | --- |
| read | a stale entry is never served: the app takes the default in its place. `ui-state/get` answers it apart (`staleList`, with why) |
| write | a write leaves what it does not know as it is. Another build sharing the data folder (an older executable still on the machine) may know it, so nothing is removed silently |
| remove | on purpose: `ui-state/prune` removes every stale entry and answers what it removed; in the app, *Remembered layout…* in the menu **⋯** lists what is remembered and what is stale, with **Remove stale entries** and **Reset the layout** (everything of this executable forgotten) |

A file that cannot be read as one of ours reads as empty and is replaced at the next write: what it remembered is a convenience, never a reason not to start.

### How the shape is written

```text
the renderer   uiState.set(key, value)   shown at once; the writes of a moment are gathered into one
                 -> ui-state/update { target, patch }   (400 ms after the last change)
the window     the main process reports its size when it changes (dmt:window-bounds), the renderer
               writes it like the rest. The window is made before the backend runs, so the main
               process reads its size from the file itself, once, at the start; a size that would
               stand off every screen (a screen unplugged since) gives way to the default
closing        the main process asks the page to write what is still waiting (dmt:flush), with the
               last size of the window, and closes once it has (1.5 s at most)
starting       the renderer reads the shape of its target before the first page is shown, so
               nothing moves once it is there
```

Before the data folder kept the shape, the browser of the app did (`localStorage`): the first start that finds nothing for its target takes those values over, then removes them from the browser.

### The apis

`ui-state/get { target, targetIdList? }` (the valid entries of a target and every stale entry; with `targetIdList`, the entries of a target not in it are stale too), `ui-state/update { target, patch }` (each entry of `patch` declared and of its type, else nothing is written; `null` forgets an entry), `ui-state/prune { targetIdList? }`, `ui-state/reset { target }`, `ui-state/entry/list`. None needs a project.

## Several windows on one data folder

### What is required

**The executables of one build share a data folder** (`DbMigrationTool`, `MigrationCheck`, `Sql2FetchXml` standing beside one another: [Build targets](dmt_impl_build.md#build-targets)), and a person may open several of them at once, or two windows of one. Each window has a backend of its own (`dmt serve`) over the same files: the workspace, its objects, the config. Two of them writing one file at the same moment would lose a change (each read the list, each wrote it back with its own line) or leave a file half of each. The requirement:

- **The data is never broken by two windows**: no change lost, no file half written, whatever the windows do and in whatever order.
- **A person sees which window works**, and can choose it at any time, with one click; nothing is taken from a window without a person doing something.
- A window not working shows what it had, without hiding it: it is not closed, nor emptied.
- What runs on its own (a run of an execution, started by a window) is not stopped by a window being chosen.

### What it is now

**One window writes an area at a time: the one holding the lease of that area** (`dmt/core/app_instance.py`, in Rust `rust-core/src/app_instance.rs`; `view/InstanceCover.jsx`). **The areas are the workspaces of the tools (`data`) and the workspace of Migration check input (`input`)**, which share no file ([chk_impl_input.md](chk_impl_input.md#the-input-workspace)): a window of the input tool and a window of the tools work at once, neither covered (the user, 2026-12-07: the input tool works independently). Another solution may take its place later (a lock per workspace, writes merged instead of refused); what is required stays.

```text
{data}/instance/{id}.json           a backend serving a window: { id, pid, target, name, area, timeStart, timeBeat },
                                    beaten every 3 s; gone when it ends, stale when its process is gone or it
                                    has not beaten for 15 s (removed by whoever finds it so)
{data}/instance/lease.json          { id, time }: the backend that may write the workspaces of the tools
{data}/instance/lease-input.json    { id, time }: the backend that may write the input workspace
```

**The area of a window is that of the workspace it shows**: the project of its calls (`area_of_root`: the input workspace is `input`, any other `data`), so the window of an executable holding both modes moves to the other area when it changes its mode, and the input tool alone is always in `input`. A window asks only once its workspace is known (`store.projectRoot`), and again when it changes.

| | |
| --- | --- |
| a backend starts (`dmt serve`) | it registers; it takes no lease yet (it does not know which workspace its window shows) |
| the window asks (`instance/state { target, name }` with the project it shows, every 2 s, when the window is looked at again and when its workspace changes) | the area it shows now is written in its registration; nobody alive holding the lease of that area (or the one holding it showing another area now): it takes it. Answers whether it holds it, and the other windows showing that area |
| a window without the lease of its area, others showing it | **covered**: a cover over the whole window, half transparent, saying which windows show that area too, the page still seen under it |
| a click on the cover (`instance/take`, with the project it shows) | it takes the lease of its area, and reads everything again (the other window may have changed it); the window that had it is covered at its next question |
| the window holding it closes (or dies), or turns to the other area | its file goes (or turns stale), or says another area: the next question of another window finds nobody holding it, and that window takes it |
| a write of a backend without the lease of the area written | **refused** (`-3`): every write of a frontend object and of an input resource asks first (`WRITE_GUARD` of `dmt/schema/frontend_object_write.py`: the items, their lists, the entry, a partition emptied, an input file), whatever asked for it; the area is that of the workspace of the api call (`WRITE_ROOT`, set by `api_call`) |

- The cover is what a person sees; the refusal is what keeps the files. A request sent just before the cover came is refused, and says why.
- What is guarded: the frontend objects (every resource, the config layers, the queries kept). Not guarded: `ui-state.json`, which is written per build target (two windows of one executable share it: the last shape written wins, which loses no data); the message log, appended a line at a time.
- A run of an execution is a process of its own (`python -m dmt mig-exec run …`), not a window: it registers nowhere and is never refused. It writes its own run folder, and the items of its execution, which no window writes while it runs.
- Only `dmt serve` registers: the command line and `dmt stdio` work as before, on a data folder a window may have open (a person using both is told nothing).
- **The Rust backend and the python backend it starts are one window** ([dmt_impl_rust.md](dmt_impl_rust.md#passing-on)): the Rust `dmt serve` passes python the calls it does not answer, both on the same data folder. The Rust one registers the window, beats it and answers `instance/state` and `instance/take`; it gives python its id and its process (`DMT_INSTANCE_ID`, `DMT_INSTANCE_PID`), and python registers nothing, takes that id for every write it asks the lease for, and ends when that process is gone (`_parent_watch`); the registration of a Rust backend killed turns stale like any other.
- **A call sees what another process wrote before it**: an object a backend keeps read is looked at again at the start of every api call (`call_begin` of `dmt/core/workspace_object.py`, called by `api_call`), besides every 50 ms; what the Rust backend writes is read by the next call python answers.

## A config folder beside the executable

<a id="a-config-file-beside-the-executable"></a>**A tool handed to someone to do one thing is told where its things are by a file beside it.** A file named `config.yaml` beside the executable names the folders the tool works in; none there, the tool is as ever. It is neither the settings above (a person's choices on a machine, in the data folder) nor the semantic config of a workspace: it is what the one who prepares a task gives with the executable to whoever does it (a check run on production), and it travels with the executable, in one folder.

**The Migration check execution tool has it first** ([The config file](chk_impl_exec_tool.md#the-config-file): `rust-check-exec/core/src/config.rs`); another tool takes it the same way, with a format of its own:

| | |
| --- | --- |
| where | `config.yaml` beside the executable (on macOS beside the `.app`); before it, said for a test or a page in a browser: an option of the command line serving the apis (`--config PATH`: the file, or its folder), then the environment (`CHK_CONFIG` for that tool: each tool names its own) |
| the file | a format id of the tool's own (`dmt.check-exec-config/2`), a flat list of keys, each under two lines saying what it is (in English and Japanese: a person changes it by hand), `description` (what the folder is for, shown as written). A key the format does not have is wrong, as in the settings ([Reading and writing](#reading-and-writing)) |
| what it names | **folders, not files**: a folder a kind of thing (connection files, plan files, results). Every path is relative to the folder of the config file, or whole |
| what the folders hold | **plain files a person reads and changes**: under any names, told by what they hold and never by their names, never a pack and never named by an id; listed for a person to choose from, read again when asked. What is no file of a kind the tool knows is said, and left where it is |
| what must not be chosen | said by a key of its own (the output folder `shown`, `fixed` or `hidden`), enforced by the core and shown by the page (a control it fixes greyed out saying why): never a mode in which nothing can be chosen |
| wrong | never a crash: each thing wrong is a problem with a code the page words (`{ code, key, value, detail }`), said under the head with the file; nothing runs until it is put right |
| what the tool writes | under the folder of results, a folder of its own a run: named by its local time with its zone (`20261222_20152300+09`), so runs never meet; no secret ever |
| prepared | by a guide of the tool itself (a questionnaire: where, the names of the folders, the options; the folder then misses only the tool), by a command of its command line (`chkexec folder-new DIR`; `folder-sample`: with examples), and by the app that has what goes into it; all three write the same text of the file |

**Before 2026-12-23 the folder was `config/` and fixed the setup** (the format `dmt.check-exec-config/1`, the mode `fixed-run`: a plan as a locked pack, connection files by fixed names, nothing to choose). It gave way to this: whoever runs a check chooses among files they can read, rename and change.
