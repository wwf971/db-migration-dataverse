# Migration check execution tool

Runs a migration check plan where the check is run (production), one action at a time, and writes what it found into an output folder. Rust, with a window of Tauri: one executable, `MigrationCheckExec`, that keeps no data and needs neither python nor node on the machine.

A person sets three things and starts:

1. **the check plan**: chosen from the list of the plan files (YAML, `dmt.check-input/1`: a plan kept in versions, written by the app's *Export › For the execution tool…* or by Migration check input; or a check plan exported from the app as it is, *Export… › YAML files*: `dmt.resource/1`, what its file alone cannot say left out and said), or a file from elsewhere (a pack is still read; a locked one is checked against its lock);
2. **the database connections**: the connection files listed once (YAML, `dmt.resource/1`), each put under the side it is of (and renamed, changed, copied or deleted from its row); several of a side are accounts of one environment, a pool made for the run. A connection is also made in the tool and saved as such a file;
3. **the output folder**: each run is a new folder under it, `{folder of the plan}/{time of the run}`. **One check item can be run alone** (*What is run › One check item*, under the plan chosen): its run and its workbook then go into a folder of its own, the one it names in the plan file, else `{folder of the plan}/{its place}.{its name}`. As each check item ends, an Excel workbook of its rows with problems is written by itself (the window locked meanwhile), into the folder the check item names in the plan file, else into `export/` of the run; unticked on the first page, or `autoExcel: false` in `config.yaml`, none is.

**What there is to choose from is what the folders of `config.yaml` hold**, a file beside the exe naming a folder of connections, a folder of plans and a folder of results ([The config file](../doc/chk_impl_exec_tool.md#the-config-file)): plain YAML files under any names, told by what they hold, changed by hand when needed. *Prepare a folder for the tool…* (the menu of the head) makes such a folder step by step; `chkexec folder-sample DIR` writes one with examples in it. With no `config.yaml`, every file is chosen through the system's dialogs.

Then one press an action (件数比較, データ比較), the bar at the top showing where the run stands; what is done stays to be looked at. Without a plan file at hand, *Try the demonstration* sets up an example plan and two databases simulated inside the tool: only the output folder is chosen ([`doc/chk_impl_exec_tool_demo.md`](../doc/chk_impl_exec_tool_demo.md)). *Examine an output folder…* (in the menu ⋯ of the head) reads a folder written earlier, says whether its results came from its plan, and exports it as one file (xlsx, json).

Its design: [`doc/chk_impl_exec_tool.md`](../doc/chk_impl_exec_tool.md); the output folder: [`doc/chk_impl_exec_tool_output.md`](../doc/chk_impl_exec_tool_output.md).

```text
core/          the crate chkexec: the actions run, the output folder written, examined and exported;
               every capability an api (src/api.rs); a command line (src/bin/chkexec.rs). What a check
               action means (the plan read and compiled, an action run, the operators, the driver) is
               shared with every Rust program of the repository: ../rust-common/ (doc/dmt_impl_rust.md)
app/           the window: src-tauri/ (Tauri, one command handing the page's calls to the core),
               frontend/ (the page: React, mobx, vite, the Material UI kit of react-comp-misc),
               script-build/ (run-build.js: mac, win)
tests/         held against the Migration check itself (python)
```

It is a member of the Cargo workspace at the root of the repository (`../Cargo.toml`): its build is `../target/`.

## Running it from the source

Needs Rust (rustup, stable), node, a checkout of react-comp-misc (`CHK_REACT_COMP_MISC`, else `{workspace}/2025/react-comp-misc`) and, for the plan read (drawn with the views of the Migration check on the card diagram framework), a checkout of react-doc (`CHK_REACT_DOC`, else `{workspace}/2026/react-doc`) and the renderer of the app in this repository (`../app/frontend/src`).

```sh
cd app && npm install
npm run dev                    # the window, over the page of vite (45411)

# or in a browser: the core answering over http, and the page
cargo run -p chkexec --features dev-server --bin chkexec -- serve --port 45410
npm run dev:frontend           # http://localhost:45411/?backend=http://127.0.0.1:45410
```

Without the window:

```sh
cargo build -p chkexec --bin chkexec
../target/debug/chkexec run --plan plan.yaml --source legacy.yaml --target cloud.yaml --out out/ --export out/result.xlsx
../target/debug/chkexec examine out/
../target/debug/chkexec pack-check pack.zip       # a pack held against its lock, as JSON (ends 1: locked and changed since)
../target/debug/chkexec export out/               # the results as a workbook, into out/export/ under the time
../target/debug/chkexec folder-sample sample/     # a folder for the tool, with examples (a plan file, two connection files)
cargo run -p chkexec --features dev-server --bin chkexec -- serve --port 45410 --config sample/   # the page working in it
```

## Building it

```sh
cd app
node script-build/run-build.js win     # build/win/MigrationCheckExec.exe: one file, cross-built on macOS; and build/folder-sample/
node script-build/run-build.js mac     # build/mac/MigrationCheckExec.app
```

The Windows build needs the Rust target `x86_64-pc-windows-msvc`, `cargo-xwin` (`cargo install cargo-xwin --locked`) and LLVM (`brew install llvm lld`). On the machine the exe needs the WebView2 runtime (part of Windows 11, and of an updated Windows 10) and nothing else.

## Tests

```sh
cargo test -p chkexec -p dmt-base -p dmt-logic -p dmt-etl -p dmt-driver -p dmt-pack -p dmt-check   # what is pure, and the demonstration run whole by the apis
cd app && npm run test:frontend                 # the words of the page
# against the Migration check and its mock Web API: the python of ../backend, and ../target/debug/chkexec
python3 tests/reference_test.py                 # one plan run by both: every row the same
python3 tests/ntlm_test.py                      # the ntlm sign-in
python3 tests/format_test.py                    # the lists of the input format in both; a locked pack checked the same by both
```

**A check action means here exactly what it means in the Migration check.** After a change of either that touches an operator, a condition, a comparison, how a row finds its row or the format, change the other and run `tests/reference_test.py`.
