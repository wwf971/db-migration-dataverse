# Migration check execution tool

Runs a migration check plan where the check is run (production), one action at a time, and writes what it found into an output folder. Rust, with a window of Tauri: one executable, `MigrationCheckExec`, that keeps no data and needs neither python nor node on the machine.

A person sets three things and starts:

1. **the check plan file**: a pack (zip, `dmt.pack/1`; a pack of Migration check input written before, `dmt.check-input-pack/1`, is read the same) or a versioned plan file written by Migration check input (`dmt.check-input/1`). A locked pack is checked against its lock as it is read: intact, its lock and its hash are said quietly; changed since it was locked, a red warning, which the run keeps among its problems (a warning, never a refusal);
2. **the database connections**: a connection file of each side, as the other tools export it (`dmt.resource/1`; it holds no secret, the secret is typed and kept nowhere);
3. **the output folder**: empty, or not there yet.

**Beside a config folder** (`config/` in the folder of the exe: `config.yaml` naming a plan file and the connection file of each side), it starts with all three fixed: filled in, not editable, and each *Start* written into a new folder of `config/` named by its time ([The config folder](../doc/chk_impl_exec_tool.md#the-config-folder)). `chkexec config-sample DIR` writes one that runs anywhere (its databases the demonstration's), with an example of real connections to copy from.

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

Needs Rust (rustup, stable), node, and a checkout of react-comp-misc (`CHK_REACT_COMP_MISC`, else `{workspace}/2025/react-comp-misc`).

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
../target/debug/chkexec run --plan pack.zip --source legacy.yaml --target cloud.yaml --out out/ --export out/export/result.xlsx
../target/debug/chkexec examine out/
../target/debug/chkexec pack-check pack.zip       # a pack held against its lock, as JSON (ends 1: locked and changed since)
../target/debug/chkexec config-sample out/config  # a sample config folder (the demonstration's databases)
cargo run -p chkexec --features dev-server --bin chkexec -- serve --port 45410 --config out/config   # the page fixed by it
```

## Building it

```sh
cd app
node script-build/run-build.js win     # build/win/MigrationCheckExec.exe: one file, cross-built on macOS; and build/config-sample/config/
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
