<!-- Building the app into its executables (build targets, packages, the build command) and delivering a build to a test machine. Parent document: dmt_impl.md -->

# Building and Delivering: Design

One source is built into **several executables**. Each executable is a **build target**: it has its own name and icon and holds some of the tools of the app. A target is packaged in one of a few ways (a **package**), and a finished build is copied to a test machine.

```text
app/app-target.yaml            the build targets
  DbMigrationTool                the migration tool, with the migration check, its input tool and the SQL to FetchXML tool inside it
  MigrationCheck                 the migration check, with its input tool (its input mode)
  Sql2FetchXml                   the SQL to FetchXML tool alone
        │
        │  node script-build/run-build.js <package>... [--target <id>,...]
        ▼
app/build/win/                 a folder: one executable per target, everything else shared
app/build/win-single/          one portable file per target
app/build/mac/                 one app per target
rust-app/build/win/            the Rust version: one executable per target, resources/ shared
        │                        (node rust-app/script-build/run-build.js win: below, The Rust version)
        │
        │  python3 ../copy_to_dest.py, ../copy_to_dest-single.py, ../copy_to_dest-rust.py     (beside the repository)
        ▼
{destination}/multi/  single/  rust/  data/      on the test machine; data/ is never replaced
```

## Build targets

**Every target runs the same code**: the same renderer, the same backend, the same data folder and configuration. A target only says what the executable is called, how it looks, and which tools it shows. So a query kept in `Sql2FetchXml` or a migration check plan made in `MigrationCheck` is there in `DbMigrationTool` too, and a tool behaves the same in every executable holding it.

| target (`id`) | executable | tools ([The tools](dmt_impl_ui.md#the-tools)) |
| --- | --- | --- |
| `db-migration-tool` | `DbMigrationTool` | the migration, the migration check and SQL to FetchXML, and, in the input mode, Migration check input: the strip at the left of the window switches between them |
| `migration-check` | `MigrationCheck` | the migration check, with the base resources it works on (databases, connections, pools); and, in the input mode, Migration check input |
| `sql2fetchxml` | `Sql2FetchXml` | SQL to FetchXML alone: no strip |

A tool is of a **mode** ([Modes](dmt_impl_ui.md#modes): `main`, or `input`, a workspace of its own): a target holding tools of both has them all in the strip at the left of the window, a line between those of each, and opens in the one the setting `app.modeDefault` names. **Migration check input is no executable of its own** (the user, 2026-12-16; the target `migrationcheck-input` was removed): it is the input mode of `DbMigrationTool` and `MigrationCheck`; its icon stays in `app/icon/migrationcheck-input/`, the mark of the mode.

The targets are declared once, in `app/app-target.yaml`:

```yaml
targetList:
  - id: sql2fetchxml             # how the build names it: --target sql2fetchxml
    name: SQL to FetchXML        # for people: the title of the window, the small window of the start
    exeName: Sql2FetchXml         # the file name of the executable, ASCII, no extension
    appId: com.wwf971.sql2fetchxml   # its identity for the system (the taskbar groups windows by it)
    icon: sql2fetchxml/20261113  # the folder of its icon under app/icon/
    toolList: [sql2fetchxml]     # the tools it holds; it opens on the first
```

`script-build/app-target.js` reads and checks the declaration (`appTargetListRead`): no two targets share an id, an executable name or an identity, and a tool named must exist. It has three readers:

| reader | what it takes |
| --- | --- |
| the build (`run-build.js`) | which executables to make, with which name, identity and icon |
| the build of the renderer (`vite.config.mjs`) | every target with its icon as drawn, handed to the pages; and `app-target.json` written beside the built renderer |
| the main process (`electron/main.js`) | which target this process is |

**How a running executable knows its target.** One built renderer and one main script serve every target, so the target is found when the process starts:

```text
a packaged executable    by its own file name: Sql2FetchXml.exe is the target whose exeName is Sql2FetchXml
from the source          electron . --target=sql2fetchxml, or DMT_TARGET=sql2fetchxml
a browser                ?target=sql2fetchxml in the address
none of these            the first target declared
```

The main process tells the page (`window.dmtApp.target`); the page then takes its name, icon and tools from the targets it was built with (`frontend/src/target.js`).

**What is shared between targets, and what is not.**

| | |
| --- | --- |
| shared | the data folder ([The data folder](dmt_impl_ui.md#the-data-folder)): the workspace, its resources, the queries kept, `config.yaml`, the python found; and, beside it, the input workspace of every target holding the input tool (`{data folder}-input`) |
| of each target | what its browser keeps: the size of its window, the language chosen, what was folded. The first target keeps the folder it always had; another one has a folder named after its executable |

**A new target** is a block of `app-target.yaml` and an icon folder ([The icons](#the-icons)). **A new tool** is added to the renderer (`frontend/src/tool.js`) and to the tools a target may name (`TOOL_ID_LIST` of `app-target.js`).

## The build command

```text
node script-build/run-build.js <package>... [--target <id>[,<id>...]] [--clear-build-dir]
node script-build/run-build.js --list

  package             win | win-single | mac; several may be given
  --target            the build targets to make, by id: one, or several separated by commas
                      (or --target given several times). Left out, or --target all: every target
  --clear-build-dir   the folder of the package is emptied first
  --list              the targets declared; nothing is built
```

| command | makes |
| --- | --- |
| `node script-build/run-build.js win` | every executable in `build/win/` |
| `node script-build/run-build.js win --target sql2fetchxml` | `build/win/` holding `Sql2FetchXml.exe` alone |
| `node script-build/run-build.js win win-single --target db-migration-tool,migration-check` | the folder holding those two, and their two portable files |
| `npm run build:win -- --target sql2fetchxml` | the same through the scripts of `package.json` (`build:win`, `build:win:single`, `build:mac`, `build:all`) |

A build always starts with the renderer (vite), then the diagram viewer an exported HTML file holds (`vite.viewer.config.mjs`, into `dist/viewer/`: [The viewer](dmt_impl_plugin_er_diagram_html.md#the-viewer)), then the runner of react-doc's yaml utilities, bundled into one file (`script-build/yaml-runner-build.js`, into `build/yaml-runner/`: [dmt_impl_yaml_text.md](dmt_impl_yaml_text.md)), then packages. The folder of a package holds **the targets asked for and no other**: an executable of a target left out, made by an earlier build, is removed.

**The time a file of a build was modified says when its content last changed.** electron-builder writes every file anew at each build, Electron's own too, which never change. So a file made again with the same bytes gives way to the one already in the output (`placeKeepingUnchanged`), and keeps its time: after a change of the renderer, the files of the renderer are new and nothing else is. The delivery below goes by that time. `--clear-build-dir` empties the output, so everything is new after it.

Started from an editor whose process sets `ELECTRON_RUN_AS_NODE`, unset it first (`env -u ELECTRON_RUN_AS_NODE node script-build/run-build.js win`).

## Packages

| package | output | per target |
| --- | --- | --- |
| `win` (the **multi** build) | `build/win/` | one executable each, in one folder, sharing everything else |
| `win-single` | `build/win-single/` | one portable file each: it unpacks itself when started, and shows its icon meanwhile |
| `mac` | `build/mac/` | one `.app` each, to try a packaged app on the build machine |

Windows packages build on macOS, with no Wine. Each package has a config of electron-builder in `script-build/` that says nothing of a target; `run-build.js` adds the name, the identity and the icon of the target being built and hands electron-builder the result.

### One folder, several executables

```text
build/win/
  DbMigrationTool.exe      the first target asked for: made by electron-builder
  MigrationCheck.exe, Sql2FetchXml.exe   the other targets: the same executable under their own names, each with its own icon
  *.dll, *.pak, locales/   Electron's own files                     ─┐
  resources/                                                         │ one copy, used by
    app/                   main process, preload                     │ every executable
    frontend/              the built renderer, app-target.json       │
    backend/dmt/           the python package                        │
    backend/dmt_example/   its example data (example-data/)          │
    backend/type_system/   the type system (types/python/)           │
    plugins/               the plugins, a folder each (plugins/)     │
    react-doc-package/     the types of the doc page                 │
    yaml-runner/           react-doc's yaml utilities, one file     ─┘
```

**A build without its plugins fails** (`pluginStagedCheck` of `app/script-build/run-build.js`, used by the build of the Rust version too): every folder of `plugins/` holding a `plugin.yaml` must be in `resources/plugins/` of what was built. Left out, nothing else would say so: the app would start and show no plugin.

An executable of Electron is the browser itself; what the app is lies in `resources/`, which the executable reads from the folder it stands in. So a second target needs no second copy of anything but the executable: `run-build.js` copies the first one under the name of the target and writes the target's icon and names into it (`executableDerive`, with the library electron-builder itself uses to set an icon). Started, it reads the same `resources/` and finds its target by its own name. The app's own code is a plain folder (`resources/app/`, `"asar": false` in the configurations of electron-builder), not an `.asar` archive: it is a few small files, and an editor built on Electron (VS Code) opens any `.asar` it walks into as an archive and keeps it locked, so the next build could not replace it.

**What is shared and what is not, in size.** The executable is the large part of Electron (about 210 MB); its other files and the app's own are about 80 MB. Two targets in one folder are therefore about 500 MB, where two separate builds would be about 580 MB: the files are shared, the executable is not.

The alternative is a small launcher that starts the first executable with `--target`. It would save the second executable, but it is one more program to compile for Windows on the build machine, and Windows would show the launched process under the identity of the first target (the task manager, a pinned taskbar button). The copy needs nothing and is a full executable of its own.

### What a build holds

The python is the machine's, not shipped ([Which python](dmt_impl_ui.md#the-start)); react-doc neither (`DMT_REACT_DOC`): without it, everything works but what goes through the doc page (serving it, `project/init`, `example/create`), each saying so. Drawing a migration plan needs neither, and neither does anything read from a database or the SQL to FetchXML tool ([Objects the tool writes itself](dmt_impl_doc_page.md#objects-the-tool-writes-itself)).

The renderer is built from react-doc's source (its diagrams), so the build machine needs react-doc's checkout ([Where react-doc is](dmt_impl_config.md#where-react-doc-is)).

## The icons

One folder per target and per version, `app/icon/{target}/{YYYYMMDD}/`: the icon as drawn (`icon.svg`, a square, shapes only) and what is derived from it for each system. `app/icon/README.md` says what each file is for and how a new version is made. A target names its folder in `app-target.yaml`; nothing else names an icon.

| target | what its icon draws |
| --- | --- |
| `db-migration-tool` | a source database (outlined), a target database (filled), the right-angled line of a migration between them |
| `migration-check` | a source database (outlined) and a target database (filled) side by side, and over them the mark of a check that found them the same |
| `sql2fetchxml` | the letters SQL (outlined), the same right-angled line, the angle brackets of the FetchXML it becomes |
| `migrationcheck-input` | the two databases of the migration check, and over them a pencil: what is checked between them is written here. No build target now: the mark of the input mode |
| `migration-check-exec` | the two databases of the migration check, and over them the mark of something run. Not a build target of the app: the icon of the Migration check execution tool, which is built by itself ([below](#the-migration-check-execution-tool)) |

## The Migration check execution tool

**It is not a build target of the app and shares nothing of this build**: a member of the Cargo workspace of the repository's Rust programs (`Cargo.toml` at the root, [dmt_impl_rust.md](dmt_impl_rust.md)) in `rust-check-exec/`, its window Tauri, built into **one file** by `rust-check-exec/app/script-build/run-build.js` (`win`: cross-compiled on macOS; `mac`), with no Electron, no python and no data folder. Its build, what it needs and what the machine needs: [chk_impl_exec_tool.md](chk_impl_exec_tool.md#building-and-delivering). It takes from here the icon script, the rule that a file made again with the same bytes keeps its time, and where a build is delivered. `launch-dev dmt-win` builds and sends it after the app's build targets; the tools named after it, only those (`launch-dev dmt-win check-exec`: it alone; `launch-dev dmt-win sql2fetchxml`: that build target alone, without it).

<a id="the-rust-version"></a>

## The Rust version

**The Rust version of the app is built from the same build targets** (`app/app-target.yaml`), into executables of its own: the window of Tauri over the same pages, the Rust backend inside it, which passes what it does not answer yet to python ([dmt_impl_rust.md](dmt_impl_rust.md#the-window)). Built on macOS for Windows by `node rust-app/script-build/run-build.js win [--target <id>,...] [--clear-build-dir]` (`mac`: the same for the machine of the build, a check before a delivery):

```text
the pages        vite in app/, as the Electron build makes them (the renderer, the viewer, the YAML runner)
the window       cargo xwin build --release -p dmt-app --features tauri/custom-protocol --target x86_64-pc-windows-msvc
                 (LLVM's tools of Homebrew, as the Migration check execution tool); the pages inside the executable
rust-app/build/win/
  DbMigrationTool.exe              the first target, as built
  MigrationCheck.exe, …            the same executable under the name of another target, its icon and names
                                   written into it (executableDeriveIn of app/script-build/run-build.js, as the
                                   folder build of Electron derives them); it finds its target by its name
  resources/backend/dmt/           the python backend it passes to
  resources/backend/dmt_example/   its example data (example-data/ of the repository)
  resources/backend/type_system/   the type system (types/python/ of the repository)
  resources/plugins/               the plugins, a folder each (plugins/ of the repository)
  resources/react-doc-package/     what python reads beside itself, as in the Electron app's resources/
  resources/viewer/, yaml-runner/
```

- **Its window looks as Electron's**: no title bar of the system, the header line of the page is the title bar, and the buttons of the window are drawn over its right end in the size, colors and symbols Electron draws them there (`rust-app/src-tauri/src/page-script.js`); the window of each target shows its own icon and name.
- **The machine needs what the Electron app needs of it, less Node**: a python of 3.8 or later with pyyaml, requests and openpyxl, found as the Electron app finds it and remembered in the same place (`data/app-state.json`, so both use one); WebView2 (part of Windows 10 and 11). The YAML runner runs only where a Node runtime is found (`DMT_NODE`, `node` on the path): without it a YAML file a person edits is written whole, saying why ([dmt_impl_yaml_text.md](dmt_impl_yaml_text.md)).
- A file made again with the same bytes keeps its time, the executables derived included, so a delivery sends what changed.

It is delivered **beside the Electron builds, into `rust/`, with the one data folder they share** (`copy_to_dest-rust.py`, below): the executables find it as Electron's do (`{folder of the executable}/../data`). **`rust/` is the folder of every tool of Rust**: the Migration check execution tool is sent there too, beside the Rust version, and the mirror of the one leaves the file of the other (`RUST_TOOL_FILE_LIST` of `dest_data.py`). `launch-dev dmt-win rust` builds and sends every tool of Rust: the Rust version (every build target) and the Migration check execution tool.

## Delivering a build to a test machine

The app is tried on a Windows machine other than the one it is built on. A build is copied into a folder of that machine, reached from the build machine as a mounted network share.

**The scripts that deliver stand beside the repository, not in it** (`copy_to_dest.py`, `copy_to_dest-single.py`, `dest_data.py`, `example_copy.py`, in the folder holding `db-migration/`): they name a machine and a folder of it, which is of one desk and not of the tool. This document describes the layout there and the rules of the copy, which are what matters.

```text
{destination}/                 one folder per app on the test machine
  multi/                       the folder build        python3 ../copy_to_dest.py           (after a win build)
    DbMigrationTool.exe, MigrationCheck.exe, Sql2FetchXml.exe, resources/ ...
  single/                      the portable files      python3 ../copy_to_dest-single.py    (after a win-single build)
  rust/                        every tool of Rust
    DbMigrationTool.exe, MigrationCheck.exe, Sql2FetchXml.exe, resources/ ...
                               the Rust version        python3 ../copy_to_dest-rust.py      (after node rust-app/script-build/run-build.js win)
    MigrationCheckExec.exe     the Migration check execution tool, one file   python3 ../copy_to_dest-check-exec.py
                               (after node script-build/run-build.js win in rust-check-exec/app); it finds no data folder,
                               and no config.yaml beside it (every file is chosen by hand there)
  check-exec-folder-sample/    the same tool in the sample of a folder for it, sent by the same script
    MigrationCheckExec.exe, config.yaml, 01.コネクション/, 02.検証計画/, 03.アウトプット/
                               (chk_impl_exec_tool.md#a-folder-prepared); what is written there on the machine stays
  data/                        the data folder of every executable there: written on that machine
    project/example/           with --example: an example project, when none is there
  data-input/                  the input workspace of Migration check input, made by the tool the first time
                               it is opened there: beside data/, as every executable finds it
```

The rules:

1. **The data stands beside the builds, never inside one.** The executables of `multi/`, `single/` and `rust/` all find it as `{folder of the executable}/../data` (the input workspace as `../data-input`, beside it), so every target and both packages work on the same workspaces, and replacing a build cannot touch them.
2. **`multi/` (and `rust/`) is a mirror of the build, and only what changed is sent.** A file is copied when the machine does not have it, or when it is newer in the build than its copy there, by the time each was modified; a file with the same time and the same size is left alone, and the copy is never read back to compare. What the build no longer has is removed there, so a file of an older build never lingers. A data folder is skipped wherever one stands, and so is the file of another tool of Rust in `rust/` (the Migration check execution tool's, which its own script sends; its old place, `check-exec/`, is removed by that script when it holds the tool alone). A portable file is sent by the same rule.
   - *The same time* allows for what a file system keeps of it: a share keeps less of a time than the disk of the build machine, so two times closer than two seconds are one. Compared exactly, an unchanged file would look newer than its copy forever.
   - Since a build keeps the time of a file it did not change ([The build command](#the-build-command)), a delivery after a small change sends the few files that changed, not Electron again.
3. **Into `data/` the scripts only ever add**: the folder itself, and with `--example` an example project, only when none is there. What was made on the test machine (connections, what was read from databases, queries kept) is the record of the work done there.
4. **A build in use is not half replaced.** While the app runs on the test machine, Windows holds Electron's own files. The copy then replaces `resources/` alone (the renderer, the backend, the main process: what a new build really changes), adds an executable the machine does not have yet (a build target built for the first time is held by nothing), and says which held files are older than the build, with the command ending the processes that hold them; the running app keeps the old code until it is started again. A held file is the file of a running process, which need not have a window.
5. **Nothing is written before the share is known to be mounted**, so a build never lands in a local folder of the same name.
6. **Every target that was built goes along**: the mirror takes the whole folder, and the portable files are copied one by one.

The two steps are one command of the launcher of the workspace: `launch-dev dmt-win [--multi | --single] [--target <id>[,<id>...]] [--example] [--clear-build-dir]`, which builds what is asked and sends it; `launch-dev dmt-win rust` the tools of Rust ([The Rust version](#the-rust-version)). While the Rust version runs there, its executable is held and only `resources/` is replaced; an executable of the same name in `multi/` is another program (`taskkill /IM` ends both).

On the machine, open the executable of the target wanted: it works in the folder worked in last, else the first of the data folder.
