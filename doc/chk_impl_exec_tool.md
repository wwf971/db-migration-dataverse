<!-- The Migration check execution tool: a small executable of its own (Rust, a Tauri window) that runs a migration check plan on production, one action at a time, and writes what it found into an output folder. What it is made of (the core, the window), the plan file and the plan as run (its hash), how a plan is compiled, connections and their secrets, a run (its setup, an action: prepare, batches by workers, attempts, merge), what makes it hold on production, an output folder examined (whether its results came from its plan), the export as one file, the config folder beside the executable (the mode fixed-run: the setup fixed by it, each run a folder of it; its sample), the window, the demonstration (chk_impl_exec_tool_demo.md), the apis, the command line, building and delivering, its tests. The output folder itself: chk_impl_exec_tool_output.md. Parent document: chk_impl.md -->

# The Migration check execution tool: Design

**The Migration check execution tool** (移行検証実行ツール; the executable `MigrationCheckExec`, its source in `rust-check-exec/`) **does one thing: it runs a migration check plan, one action at a time, and writes what it found into a folder.** It is meant for the production environment, where the [Migration check](chk_impl.md) itself (a workspace, plans being written, a python beside it) is more than is wanted: a person there chooses three things (a check plan file, the connections of the two databases, an output folder), presses *Start*, and then presses one button per action.

```text
Migration check input                 the Migration check execution tool                    the output folder
  a pack (zip), or a plan file  ──▶   1 the plan file read, a plan and a version chosen     check-exec.yaml       the run
  (dmt.check-input/1)                   compiled: errors stop it, what is left out is said  plan/                 the plan, frozen
the other tools                       2 a connection of each side, its secret typed          action/001_data_…/
  a connection file each side   ──▶   3 an output folder: empty, or not there yet              result.yaml         the truth of an action
  (dmt.resource/1, no secret)         Start: who each connection is; the plan frozen           rows.jsonl          every row it read
                                      then, a press an action:                                 temp/b…_t…_w….jsonl one worker, one batch,
                                        prepare · batches by workers · merge           ──▶                         one attempt
                                      Export: the results as one file (xlsx, json)          log/run.jsonl
```

| | |
| --- | --- |
| **It holds nothing.** | What it knows while its window is open is in memory: the plan read, the connections, the secrets typed. What it writes, it writes into the output folder a person chose (started beside a config folder, into a new folder of it: [The config folder](#the-config-folder)), and no secret ever. Closed, nothing of it is left but that folder. The one thing it puts in the temporary folder of the system is the pack of the demonstration, removed when the demonstration is left and when the window closes, and on demand ([Its temporary files](chk_impl_exec_tool_demo.md#its-temporary-files)); the window's WebView2 keeps its own profile (its cache) in the folder of the app's data (Windows: `%LOCALAPPDATA%\com.wwf971.migration-check-exec`) |
| **It runs what the Migration check runs.** | A check action means here exactly what it means there ([chk_impl_action.md](chk_impl_action.md)): the same rows read, found and judged the same way. The two are held together row by row by a test ([Tests](#tests)) |
| **It is small on purpose.** | One window, three faces (the setup, a run, an output folder examined), no side panel, no tree, no setting beyond what a run is made of. Every control more is a slip more on a production machine |
| **Its backend is Rust.** | No python, no node on the machine: one executable. The core is a library of its own with a command line; the window adds no logic |

**What it is not.** It writes no plan and changes none (Migration check input does), it keeps no executions and derives none (the Migration check does), it reads no database but through the Dataverse Web API (the local database of the rehearsals is the other tools'), and it never writes to a database.

**Two things are called so, and they are not one.** A *migration check execution* (`check-exec` in the ids, paths and apis of the Migration check: [The execution](chk_impl.md#the-execution)) is a resource of a workspace: a plan frozen and run there. This tool is an executable; its folder in the repository is `rust-check-exec/`, its crate `chkexec`, and what it writes is an output folder (`dmt.check-exec-output/1`), which is no resource of any workspace.

**What a check action means is shared** with every Rust program of the repository (`rust-common/`, [dmt_impl_rust.md](dmt_impl_rust.md#rust-common)): the tool's own code is `rust-check-exec/core/` (the crate `chkexec`), which names the shared parts under the names they always had (`chkexec::compile`, `chkexec::driver`). Paths below are from the root of the repository, or from `rust-check-exec/`.

| part | where | |
| --- | --- | --- |
| the plan file read; the plan as run and its hash | `rust-common/check/src/format.rs`, `plan.rs` | [The plan file](#the-plan-file) |
| a locked pack checked | `rust-common/pack/` | [The plan file](#the-plan-file) |
| a plan compiled: every action into its spec | `rust-common/check/src/compile.rs` | [Compiling](#compiling) |
| the operators of a value, values compared, row filters, AND / OR / NOT | `rust-common/etl/`, `rust-common/logic/`, `rust-common/base/src/value.rs` | the same rules as `backend/dmt/etl/`, `dmt/logic/` ([dmt_impl_etl_ops.md](dmt_impl_etl_ops.md), [dmt_impl_logic.md](dmt_impl_logic.md)) |
| a database reached: connections, how they authenticate, the Web API | `rust-common/driver/` | [Connections](#connections) |
| the actions run: batches cut, the index of a target, a batch judged | `rust-common/check/src/action.rs`, `rust-common/base/src/guid.rs` | [An action run](#an-action-run) |
| the output folder: its files written and read | `core/src/output.rs` | [chk_impl_exec_tool_output.md](chk_impl_exec_tool_output.md) |
| a run: actions one at a time, batches by workers, their rows merged | `core/src/engine.rs` | [A run](#a-run) |
| how much a run asks of each database: the workers each connection carries, the rows a request reads | `rust-common/driver/src/throughput.rs` | [Workers](#workers) |
| an output folder examined; the export | `core/src/examine.rs`, `export.rs` | [An output folder examined](#an-output-folder-examined) |
| every capability by a name | `core/src/api.rs` | [The apis](#the-apis) |
| the command line | `core/src/bin/chkexec.rs` | [The command line](#the-command-line) |
| the window | `app/src-tauri/` (Tauri), `app/frontend/` (the page) | [The window](#the-window) |
| the config folder beside the executable: found at launch, the mode it puts the tool in (the setup fixed by it, each run a folder of it) | `core/src/config.rs`, `api.rs` (`config_load`, the refusals), `app/frontend/src/view/Config.jsx` | [The config folder](#the-config-folder) |
| the demonstration: an example plan run against databases simulated inside the tool; apart, a client of the apis | `core/src/demo/` (feature `demo`), `app/frontend/src/demo.js`, `view/Demo.jsx` | [chk_impl_exec_tool_demo.md](chk_impl_exec_tool_demo.md) |

## The plan file

**The check plan file is what Migration check input writes** ([chk_impl_input_format.md](chk_impl_input_format.md)), in the format `dmt.check-input/1`, read here by a second reader of the same format (`format.rs`: `resource_check` puts a resource in its form and refuses what no list of the format holds, as `input_format.py` does):

| file | what it holds |
| --- | --- |
| **a pack** (`.zip`, `dmt.pack/1`: [dmt_impl_pack.md](dmt_impl_pack.md); a pack of Migration check input written before, `dmt.check-input-pack/1`, the same layout, read the same) | plans kept in versions, single plans with the actions they name, the option set mappings their rules go through (`{kind}/{id}.yaml`); and whatever else was put into it, which this tool leaves where it is (scopes, things of plugins, databases), but **the connection files it carries** (`resource/connection/{key}.yaml`), offered where a connection is chosen |
| **a plan file** (`.yaml`) | one plan kept in versions (`versioned-plan`): it holds its actions whole. A single plan alone is refused: its actions are files of their own, in a pack |

- **A file holding several plans asks which one is run; a plan kept in versions, which version** (the latest when nothing is said). A version still being written in the input tool (not kept as it is) is said so where it is chosen: what is run on production is usually a version that was kept.
- **Read entry by entry, as a pack is everywhere**: a file of the pack the format refuses is said with why and the others are read; a pack of a later format is refused whole, saying to update the tool. `pack.yaml` is read for its format, its name and its lock (`entryList`, the order a person put the entries in, chooses nothing here: the plans are offered as said above); `lock.yaml` is the container's, never an entry.
- **A locked pack is checked as it is read, as every tool reading a pack checks it** ([The check](dmt_impl_pack.md#the-check); `pack_lock.rs`, the same rules and the same words as `pack_integrity` of the Migration check, held against it by `tests/format_test.py`): every file of the zip hashed, held against `lock.yaml`. Its answer is `integrity` of the plan file (`plan/open`, `setup/get`: `plan.file.integrity`): `{ isLocked: false, packHash }` of an unlocked pack, `{ isLocked: true, isIntact, packHash, packHashLocked, lockTime, problemList }` of a locked one, null of a plan file (`.yaml`, no pack). **Locked and intact**, the setup says it quietly under the file: *Locked {time} · hash {the first 12 characters}*, with a lock, the whole hash under the pointer and copied by a click. **Locked and changed since**, a red warning above everything else shown of the plan: *This pack was locked {time} and has been changed since: {problems}. What it holds is not what was locked.* **A warning, never a refusal**: the plan is read, chosen and run all the same, and the run keeps it: the manifest of its output folder says the integrity of the pack it was made of (`plan.file.integrity`), and of a pack changed since it was locked the same sentence stands first among its problems, at the level *error* (`problemList`, where *plan file*), so the export says it too (its summary: when it was locked, the hash of the pack, what changed). The head of the run, and of an output folder examined, say it as the setup does.
- **`tests/format_test.py` holds the lists of the format as this tool reads them against the format's own** (the kinds, the ways of comparing, the operators of a step with their parameters, the conditions of a filter, the options of a plan): a value added to the format that this tool does not read fails there.

### The plan as run

**What is run is one value, the plan as run** (`plan_run_build`, format `dmt.check-exec-plan/1`): the plan and the version chosen, **with its actions whole and the option set mappings its rules name**, and nothing left to look up in the file.

```text
{ format: dmt.check-exec-plan/1,
  plan: { kind, id, name, description? },   version: { number, count, alias, note, time, isLocked } | null (a single plan),
  source: { name }, target: { name }, option: { batchSize?, pageSize?, maxConcurrency?, retryMax? },
  actionList: [ an action of the format, whole: id, name, check, source, target, identify, columnList, … ],
  choiceMapList: [ the mappings its rules name: id, name, source, target, optionList, onMissing ] }
```

**The hash of the plan is the sha-256 of that value written the same every time** (`plan_hash`: keys sorted, no space; `value::canonical_json`). It names the plan wherever a result says which plan it came from ([the output folder](chk_impl_exec_tool_output.md#which-plan-a-result-came-from)): another version, an action changed, a mapping changed, an option changed is another hash. An action has a hash of its own too (`action_hash`: the action with the mappings and the options of the plan), so a result says which action, as it was written, it is of.

- An action a single plan names and the pack lacks is left out, said. A mapping a rule names and the pack lacks leaves the rule not compared, said, as the Migration check takes such a pack in.
- The hash is of what runs, not of the file: the same plan written into another pack, or with another timestamp of the pack, is the same hash; the hash of the file itself is kept beside it.

## Compiling

**A plan as run is compiled into what its actions run before anything is started** (`plan_compile`), as the Migration check compiles a plan it made of a pack ([The spec](chk_impl_action.md#the-spec)): every action into its spec (its two tables, the rows checked on each side, how a row finds its row, every column rule a pipeline, what is read of each side). It does in one module what `check_input_import.py`, `check_rule.py` and the resolver of `check_plan.py` do there.

| what is met | what becomes of it |
| --- | --- |
| **an error**: what the plan says wrongly itself (a key of no column, an expression of no pair, a step lacking a parameter, a condition of no value, a key or a condition on a column no row answers) | the plan does not run: *Start* is greyed out saying so, and the errors are listed where the plan is read |
| **an action left out**: switched off in the plan (`isDisabled`), no table on a side, a column of its key or of a condition that its table lacks | said, with why; the other actions run. The run says them in its manifest (`leftOutList`) and in its export |
| **a rule left out**: what it needs is not there (a column, the option set whose labels it compares, a table its lookup refers to) | the other rules of the action are compared; the rule is said with why (`leftOutList` of the action) |
| a rule not complete (no column of the target, a mapping the file lacks, records compared without their columns named), a column no row answers compared | compiled as *not compared*, with why, and a warning |

- **The tables of each side are those the actions describe, merged**: one table a side and a logical name, the first description winning a column and later ones adding what it lacks (`registry_build`), as the Migration check makes the tables of a plan from a pack. Two actions describing one table differently are said.
- What a plan was told (errors, warnings, notes) is shown before *Start* (*Read the plan…*), written into the manifest of the run (`problemList`), and exported with it.

## Connections

**A connection is a connection file of the other tools** ([dmt_impl_file.md](dmt_impl_file.md): `dmt.resource/1`, kind `connection`, what *Export…* writes on the page of a connection; or one a pack carries). **The tool takes no secret from a file a person chooses**: the items of a connection never hold one, and the secrets a pack exported with them carries beside its items ([The secrets of a connection](dmt_impl_pack.md#the-secrets-of-a-connection)) are left in it. **The connection files a [config folder](#the-config-folder) names are the exception**: who prepared the folder put the passwords into it so that nobody types them ([chk_impl_run_folder.md](chk_impl_run_folder.md#what-each-side-is-reached-through)), and they are used. Either way **they go nowhere else**: the copy of a connection file kept in the output of a run is written without them (`connection_file_open`, `text_without_secret` of rust-common `driver/src/connection.rs`), and no api answers one. What a connection needs beside its file is typed where it is chosen and kept in memory until the window closes:

| `auth.kind` ([Authentication](dmt_impl_connection.md#authentication)) | asked here |
| --- | --- |
| `none` | nothing |
| `bearer` | the token |
| `basic` | the password |
| `ntlm` (on-premises AD) | the password. The handshake is made on the connection a request was refused on (negotiate, the challenge of the server, authenticate: `driver/webapi.rs` `ntlm_handshake`, the messages by the crate `ntlmclient`), and that connection is signed in from then on; each worker has a connection of its own |
| `oauth-client-credentials` | the client secret; the token is asked again before it expires and after a 401 |
| `entra-user` | the password, or *Sign in…*: a code typed on Microsoft's own page (the device code flow), which leaves a refresh token in memory |

- **A side takes one connection, or several**: each is an account, and the workers of a run are spread over them ([Workers](#workers)).
- **A connection of the method `local`** (the local database of the rehearsals) **is refused, saying so**: this tool reaches a database through the Web API alone. A file holding a secret in clear is refused, as everywhere. A connection naming no url of a database (an environment not chosen yet) is refused: the file must say the url.
- *Test* asks who the connection is (WhoAmI) and shows the user id and the version of the database; *Start* asks every connection again before anything is written.
- The transport: a request is asked again while it fails for a reason that passes (the network, 429 waiting `Retry-After`, 5xx backing off), at most `retryMax` times (the option of the connection, 4); the proxy and the certificates are the system's (Windows: its certificate stores). **The proxy is applied as the system applies it** (`apply_system_proxy` of rust-common `driver/src/webapi.rs`, for the requests to a database and for the sign-in of Entra alike: [dmt_impl_connection.md](dmt_impl_connection.md#the-proxy-of-the-system)): a database on this machine (a loopback address) is never asked through a proxy, as Windows itself never sends one to a proxy, nor is a host the system says is reached directly.

## A run

**A run is a plan as run, the connections of its two sides and an output folder** (`engine.rs` `Run`). It is made by *Start*, and from then on worked one action at a time.

### The setup

| what a person sets | rule |
| --- | --- |
| the check plan file | [The plan file](#the-plan-file); with several plans or versions, which one |
| the connection of the source, of the target | [Connections](#connections); the secret of each |
| the output folder | **empty, or not there yet** (the tool makes it). A folder holding something else is refused. **A folder holding a run of the same plan** (the same hash) **is gone on with** ([Gone on with](#gone-on-with)); a run of another plan is refused |
| how much each connection carries | on its card: the batches at once as its account and the rows a request reads, each auto or a number ([Workers](#workers)); the batches at once of the run follow |

**Started beside a config folder, all of it is the folder's**, filled in and read only, and the output folder a new folder of it each *Start* ([The mode fixed-run](#the-mode-fixed-run)).

*Start*: every connection is asked who it is; then the folder is made and **the plan is frozen into it**: the file as it was given (byte for byte), the plan as run (what the hash is the hash of), the connection files, and the manifest of the run ([chk_impl_exec_tool_output.md](chk_impl_exec_tool_output.md#the-manifest)). Nothing is written before every connection answered.

### An action run

**An action runs when a person asks for it, and only one at a time** (`action_start`; `action_work`):

| phase | does |
| --- | --- |
| **prepare** | **the two tables are asked of the databases themselves** (`live_check`): whether each is there, what its set and its id are called, whether the columns the action reads are there and are what the plan says (a lookup read as a lookup). A table or a column that is not there fails the action here, in words, before a row is read. A column the database says no row answers (`IsValidForRead` false) that the plan did not know of: a rule comparing it is not compared and said; a key or a condition needing it fails the action. Then **its batches are cut** ([Batches](chk_impl.md#batches): ranges of ids, by scanning the ids of the source; or groups of the ids of a set of rows), and for rows found by a key or by an expression **the index of the target is read** |
| **batches** | each batch by one [worker](#workers), [written as it runs into a file of its own](chk_impl_exec_tool_output.md#a-batch-file); see [Attempts](#attempts) |
| **merge** | every batch done: their rows are written as one file in the order of the batches, and **the result of the action** is written ([chk_impl_exec_tool_output.md](chk_impl_exec_tool_output.md#the-result-of-an-action)): the truth of what the action found |

A row count (`row-count`) is one batch of its own kind: both tables read through (their ids, and the columns of their conditions), the rows each side's conditions keep counted.

**What becomes of a row** is what the Migration check says of it ([What becomes of a row](chk_impl_action.md#what-becomes-of-a-row): `same`, `different` with what differs, `missing`, `ambiguous`, `failed` with its cause), and **two outcomes more, for the rows read and not checked**: `filtered` (the conditions of the source leave it out) and `filtered-target` (those of the target leave its row out). So **every source row read is one line of the rows of its action**, and the number of lines is the number of rows read: a row is never without a line, and never has two.

### Workers

**A worker is a thread with a connection of its own to each side**, taking batches one after the other. Several go at once because a request spends nearly all its time waiting for the server, which can work on several side by side (why, with the timelines, and when it gains nothing: [Requests at once](dmt_core_connection.md#requests-at-once)).

**How many: each connection says how much it carries** (`core/src/throughput.rs`), two settings, each `auto` or a number, said by its file (`option.workerPerConnection`, `option.rowsPerRequest` of its data) and changed in the window (*Change…* on its card, for as long as the window is open):

| setting | what | auto |
| --- | --- | --- |
| `workerPerConnection` (1 to 64) | the batches going at once as this account | **what its database recommends**: Dataverse online says it on every answer (`x-ms-dop-hint`, read when the connection is asked who it is: *Test*, and at the start of a run), for the environment, so the connections of a side reaching one url share it; a server that says none (on premises): 4, about what one account keeps busy on Dataverse online without being throttled |
| `rowsPerRequest` (1 to 5000) | the rows one request reads with their columns | the plan's `pageSize`, else **a batch**: one request a side a batch |

- **The batches at once of a run are as many as the side whose connections carry fewer allows**, at most the plan's `maxConcurrency` when it says one (the command line's `--workers`, fewer still). Step 2 of the setup says the number and what holds it there; the manifest keeps it, and each connection with its settings, its hint and its share (`workerCount`, `workerFrom`: [The manifest](chk_impl_exec_tool_output.md#the-manifest)).
- **Worker *n* works as the account its turn gives it on each side**: the accounts of a side take turns, each as long as it carries more (two accounts carrying 4 and 2: 1st, 2nd, 1st, 2nd, 1st, 1st). With one connection a side, every worker is that account, each on its own http connection (which an ntlm sign-in needs).
- **Rows found by the same id are read from the target as the range of the ids of the page** (`action.rs` `target_between`: from the first id of the page to its last, both in, a page of `rowsPerRequest` at a time, the ids of the page alone kept): one request or two, where asking them by their ids costs one every 50 ids. The two databases keep ids in one order (SQL Server's), so the rows between the first and the last id are all those that can have one of them. Rows asked by their ids stay so (a set of rows, rows found by a key or an expression, the records lookups refer to), 50 ids a request: a url holds no more.
- A batch is taken by one worker and written by it alone into a file no other worker writes: two workers never write one file. While it goes, **its block on the page shows the worker's number**.

### Attempts

**A batch that fails is tried again, and every attempt is a file of its own** (`batch_attempt`):

- **An attempt ends done, failed (with why), or stopped, and its file says so in its last line.** A file without that line is an attempt that was cut off (the window closed, the machine stopped): never read as done.
- **A worker that is free takes the batch of the lowest place that is ready** (`engine.rs` `Schedule`), as the engine of the other tools does ([Admission](dmt_impl_execution.md#admission)): the batches are done in their order.
- **A failed batch is tried again** a little later (2 s, 4 s, … at most 30 s): until then it waits, *failed, to be tried again* on its block (red, light), and the next batches go on; once it is ready it comes before them, by whichever worker is free first. **At most `retryMax` times in one run of its action** (the option of the plan, 3). One that still fails leaves **the action failed, its other batches done**.
- **An action that failed, or was stopped, is run again by the same button**: it reads the batch files it has, keeps the batches done (a file of this plan and this action, ended done, holding as many rows as it says), and runs only the others, under the next attempt number. Its batches are those cut the first time (`temp/cut.json`), so what was done stays valid.
- *Stop* asks the batches going to end at their next page; what they found so far is not kept (a batch is done whole, or done again), what the other batches found is.
- The result of an action lists, batch by batch, every attempt with how it ended ([chk_impl_exec_tool_output.md](chk_impl_exec_tool_output.md#the-result-of-an-action)), so the files under `temp/` may be removed afterwards without losing what happened.

### Gone on with

**A run is its folder.** The window closed, the tool or the machine stopped in the middle: opened again with the same plan file and the same output folder, *Start* reads *Go on with the run*, and the run is where its folder says it is: an action whose result says done is done; any other runs again, keeping the batches its batch files say are done. Nothing is kept anywhere else, so nothing else can disagree with the folder. The connections are chosen again and their secrets typed again (they were never written).

### What makes it hold on production

- **It only reads the databases**, and a batch only reads: it can always be done again.
- **Nothing is half written where it counts**: a result and the rows of an action are written beside their place and put into it in one move; a batch file says itself whether it ended.
- **What the plan says wrongly stops before the start; what a database lacks stops an action before its first row**, each in words.
- **An action that fails never takes the run with it**: its error is said in its place, the folder is as it was, and the next press runs what is left. A failure of the tool itself inside an action (a panic) is caught the same way (`catch_unwind`), and the page says what it could not draw instead of going blank (`DrawGuard`).
- **One action at a time, each when asked**: a person sees what an action found before the next one runs.
- **One run a folder at a time** (`output.rs` `folder_hold`): a run opened (made, or gone on with) keeps the file `run.lock` of its folder locked until it is closed, so a second window of the tool, or a command line, asked for the same folder is refused in words instead of writing beside the first. The lock is the system's, not a file saying *taken*: a process that ends, however it ends, lets it go, and nothing is left to clear after a crash. On a file system that cannot lock a file the run goes on and its log says it is not held (`run-unheld`).
- **Every level says which plan it came from** ([below](#an-output-folder-examined)).
- **No secret is written, logged or shown.**

## The config folder

**A folder named `config` beside the executable puts the tool into a special mode when it starts** (`core/src/config.rs`; the mechanism, which the other tools of db-migration-tool will take: [A config folder beside the executable](dmt_impl_config.md#a-config-folder-beside-the-executable)). It holds a config file, `config.yaml`, and the files that file names by their paths inside the folder; its `mode` says which mode. None there, the tool is as ever. It is how the tool is handed to whoever runs a check on production: the person who prepared the check puts the plan and the connections into the folder beside the exe, and the person at that machine presses *Start*. **The app prepares the folder** from a migration check plan, its pools and passwords included: *Export › For the execution tool…* ([chk_impl_run_folder.md](chk_impl_run_folder.md)).

```text
{folder of the executable}/
  MigrationCheckExec.exe
  config/
    config.yaml                    the config file (dmt.check-exec-config/1)
    check-plan.zip                 the files it names, by their paths inside the folder
    source-legacy.yaml
    target-cloud.yaml
    2026-12-16_14-30-05+09/        a run: a new folder each Start, named by its time (an output folder as any)
    2026-12-16_15-02-41+09/
```

| | |
| --- | --- |
| **where it is looked for** | at launch, the first found: `--config DIR` of `chkexec serve`; the environment, `CHK_CONFIG_DIR` (the window too: a build tried with another folder); the folder `config` beside the executable (`std::env::current_exe`; on macOS beside the `.app`). Read once: a change of the folder is taken when the tool starts again |
| **a config that is wrong** | never a crash, and never the tool as ever: the folder is held, every control it would fix greyed out, and a red line under the head says the folder and each thing wrong with it, worded by its code (`setup/get` `config.problemList`: `{ code, key, value, detail, message }`, `view/Config.jsx`); nothing runs (`run/start` refused, *Start* greyed saying why) until the folder is put right, or taken away, and the tool started again |

### The config file

```yaml
format: dmt.check-exec-config/1        # always this line; a later number is refused, saying to update the tool
mode: fixed-run                        # the mode: fixed-run is the one there is
description: "移行リハーサル（本番相当環境）"   # optional: what the folder is for, shown as it is written
plan:
  file: check-plan.zip                 # a pack, or a plan file (yaml), by its path inside the folder
  id: p-rehearsal                      # optional: which plan of the file (needed when it holds several)
  version: 3                           # optional: which version (1, 2, …); the latest when not said
connection:
  source: source-legacy.yaml           # a connection file of each side (dmt.resource/1); the secrets it carries, if any, are used
  target: [target-cloud.yaml, target-cloud-2.yaml]   # several accounts of one side: a list
# or:  connection: demonstration       # the demonstration's simulated databases (the sample: below)
```

- **Every key is checked, as the settings of the other tools are** ([Reading and writing](dmt_impl_config.md#reading-and-writing)): a key unknown, a mode unknown, a format of another name, a version that is no number, a path absolute or climbing out of the folder, a file not there; each is a problem of its own (`config.rs` `Problem`: `folder-missing`, `config-missing`, `config-unreadable`, `format-missing`, `format-other`, `format-later`, `key-unknown`, `key-missing`, `mode-unknown`, `plan-shape`, `version-wrong`, `connection-shape`, `path-outside`, `path-missing`, `demo-absent`), and **a file with any of them is followed in nothing**.
- **The files are named inside the folder** (`sub/x.yaml`, `sub\x.yaml`), never by an absolute path or by `..`: the folder is whole in itself, copied to another machine as it is.
- **What the files hold is read by the apis themselves**, by their names, as they set the setup up (`Api::config_load`): the plan file opened (`plan/open`), the plan and the version chosen (`plan/choose`), each connection file added (`connection/add`). What they refuse is a problem too (`plan-unread`, `plan-which`, `plan-absent`, `plan-unchosen`, `connection-unread`, the reader's words kept as its `detail`), everything wrong said at once.

### The mode fixed-run

**The setup is what the folder names, filled in and read only; a person only runs.**

| | in the mode |
| --- | --- |
| the check plan | the file, the plan and the version the folder names, opened at launch. `plan/open`, `plan/choose`, `plan/close` are refused |
| the connections | those of its files, added at launch. `connection/add`, `connection/remove`, `connection/option/set` are refused: how much a connection carries is as its file says |
| a secret, a sign-in, a test | what the connection files carry is used; the rest is **a person's, as ever**: a password or a client secret typed (it is never written to a file), *Sign in…*, *Test* (`connection/secret/set`, `connection/signin/*`, `connection/test`) |
| the output folder | **not chosen**: each *Start* (`run/start` with no `outDir`; one said is refused) makes a new folder of the config folder, named by the local time it starts with its zone, sortable (`2026-12-16_14-30-05+09`; `+0530` of a zone not of whole hours; `_2` after one started in the same second: `config.rs` `run_folder_name`, `run_folder_new`), made once every connection answered. **Runs never meet**: *Start* never goes on with a run (a run cut off stays in its folder, examined as any) |
| the demonstration | *Try the demonstration*, *Leave the demonstration* refused (greyed in the menu, saying why); a folder saying `connection: demonstration` has its own ([The sample](#the-sample)) |
| what else | *Examine an output folder…*, a run worked action by action, the export: as ever |

- **The core enforces it** (`api.rs` `fixed_refuse`): an api changing what the folder fixes is refused (`-4`) whoever asks, saying what is fixed and the folder (*the check plan is fixed by the config folder D:\tools\config: the tool runs the plan it names, and no other*; the page says it in Japanese by its form, `JA_PATTERN_LIST`).
- **The page shows it**: a line under the head in the setup and in a run made of it (*The setup is fixed by the config folder {dir}: …*, the folder's `description` above it in the setup), every control it fixes greyed out where it stands saying why (`disabledWhy`, `WhyDisabled`: *Fixed by the config folder beside the tool ({dir})…*), the third step showing the config folder and the name a run started now would have (`runFolderExample`). `view/Config.jsx`, `store.isFixed`, `store.fixedWhy`.

### The sample

**A config folder that runs anywhere, with no database at hand**: `connection: demonstration` says its databases are the demonstration's, simulated inside the tool ([A config folder of the demonstration](chk_impl_exec_tool_demo.md#a-config-folder-of-the-demonstration)). The core opens its plan (the example plan, a pack in the folder) at launch as any; the page, seeing the config say so, starts the demonstration through its apis as ever (`demo/start`), which keeps that plan and adds the two connections. The setup is fixed as any, and the demonstration says itself on every face as ever.

`chkexec config-sample DIR` (the api `demo/config-sample { path }`) writes one into a folder that holds no `config.yaml`; the same bytes every time:

```text
config/
  config.yaml                  mode fixed-run, the example plan, connection: demonstration; every key commented in English and Japanese
  demo-check-plan.zip          the example plan, a pack of the plan alone (it carries no connection)
  example-real/                an example for real databases, read by nothing: its files copied up into config/ to be used
    config.yaml                the connection file of each side, commented
    source-legacy.yaml         a connection file of a server on premises (ntlm)
    target-cloud.yaml          a connection file of Dataverse online (oauth-client-credentials)
```

The build writes it too (`build/config-sample/config/`), and the delivery places it beside a copy of the exe, in a folder of its own ([Building and delivering](#building-and-delivering)).

## An output folder examined

**An output folder is read by nothing but its files, and held against the plan it says it came from** (`examine.rs` `folder_examine`; in the window, *Examine an output folder…* in the menu of the head, ⋯, in the setup). It needs no connection and no plan file: the folder holds the plan.

| level | what must hold |
| --- | --- |
| the plan | the plan as run kept in the folder hashes to what the manifest says; the plan file kept hashes to what it says; compiled again, it gives the actions the manifest lists, each of its hash |
| an action | its result says the hash of the plan and its own hash; its rows are the file the result says (their number, their sha-256) and as many lines as its batches read |
| a batch | each batch file still there says the plan and the action it was run for, ended done, and is the file its result says (its sha-256) |

**What does not hold is said, never mended** (`integrity.checkList`): a result of another plan, rows changed since their result was written, a batch file of another action. A folder whose every result came from its plan says so in one line. The same page as a run shows it, read only: the bar of the actions, each action with its counts and its rows.

### Exported as one file

**The results of the actions are the truth; the export is a copy of them for people** (`export.rs`, the button *Export…* of a run and of a folder examined). It reads the output folder as it lies and computes nothing again:

| format | holds |
| --- | --- |
| `xlsx` | a workbook (in Japanese or English): *Summary* (the run, its plan and hash, its sides, whether its results came from its plan), *Actions* (a row an action: its counts, its state), *Differences* (every row that is not the same, a line a column that differs, the column by its logical name and its display name; cut at a million lines, saying so), *Left out* (the actions that did not run, what the plan was told) |
| `json` | one value (`dmt.check-exec-export/1`): the run as examined, each action with its result and its rows that are not the same (100 000 an action at most, saying when cut) |

A run not complete is exported as far as it is, saying so. The rows that are the same are never exported: they are counted, and listed in `rows.jsonl` of each action.

## The window

**One window, small (900 × 680), three faces, no side panel and no tree** (`app/frontend/src/`):

| face | what it shows |
| --- | --- |
| **the setup** (`view/SetupView.jsx`) | three numbered steps on one page (the check plan, the database connections, the output folder) and *Start* at the foot, greyed out saying what is still missing. *Read the plan…* shows the actions that run, those left out, what the plan was told. Started beside a config folder: filled in and greyed out, a line under the head saying the folder ([The mode fixed-run](#the-mode-fixed-run)) |
| **a run** (`view/RunView.jsx`) | **the bar of the actions at the top**: a segment an action, all of one width (never stretched over the bar; more than a line holds wrap), its number at its left and the name of its action after it, in the color of where it stands (not run yet, running, done and clean, done with differences, failed, stopped), the action shown framed. Under it the one action shown (`view/ActionPanel.jsx`): what it checks; while it runs its phase, **its batches as a map of blocks** (`BlockMap` of the kit, as the Migration check draws them: a block a batch in the color of where it stands, waiting, going (with the number of its worker on it), done with every row the same or not, failed, stopped; under the pointer its rows, its worker, its attempts, what it found), its rows; once done its counts, the same map, the columns that differ (each by its display name, its logical name beside it, as wherever a column is named), **its rows that are not the same** a page at a time, **as a list or side by side** (`PageModeSwitch` beside the pager: the row of the source at the left, the rows of the target it found at the right, only the columns something is wrong in, a line between in the color of its outcome: [chk_impl_ui.md](chk_impl_ui.md#side-by-side), drawn the same, `view/sides.js` over the app's `PairedTables`, `@dmt-shared` of its vite config; the choice kept while the window is open); **a row of the list, or a group side by side, opened whole by a click** (`view/RowDialog.jsx`, a large dialog: what the run recorded and how the row judges now, the two rows transposed, every column, a line per pair labelled by how it is compared, how the row is found thick and amber, a pair that differs red; of an ambiguous row the row of the target shown chosen among those it found: [A row whole](chk_impl_ui.md#a-row-whole); `run/row`, of a folder examined `examine/row`). At the foot **the one thing to do next**: *Run action n* (or *Stop* while one goes; *Export…* once all are done). A click on a segment shows that action again: what is done stays to be looked at |
| **an output folder examined** | the page of a run, read only, with one line saying whether its results came from its plan |

**The demonstration** ([chk_impl_exec_tool_demo.md](chk_impl_exec_tool_demo.md)): offered quietly, an entry of the menu of the head in the setup (⋯, under *Examine an output folder…*: *Try the demonstration*), it sets up an example plan and two databases simulated inside the tool, a person choosing only the output folder; a line under the head says, on every face, that what is shown is the demonstration.

- **Drawn with the Material UI kit of react-comp-misc** (`@wwf971/react-comp-misc/mui`: its theme, `ActionButton` with `disabledWhy`, `DataTable`, `FormDialog`, `DetailDialog`, `FilterChipSet`, `PagerBar`, `NumberField`, `SelectField`), given its words and its store by `src/kit-host.js`, so it looks as the other tools of db-migration-tool do (`@react-doc-apps/AGENTS.md`, *The general components*).
- **The page keeps nothing**: its store (`src/store.js`) is what the core answered last; while an action goes it asks `run/state` every 400 ms. The language follows the system and is switched in the head (`src/i18n.js`; Japanese in `src/i18n-ja.js`, keyed by the English text; what the core says in English of a column rule is said in Japanese by its form, `JA_PATTERN_LIST`). **Every component of the page that draws a word is an observer** (`observer` of mobx-react-lite): `t()` reads the language shown, and a plain function component under one that observes would keep its words in the language it was first drawn in; a label handed to a component of the kit that does not translate it (the compact `SelectField`) is handed translated.
- **Its words**: an action is a *Count comparison* (件数比較, `row-count`) or a *Data comparison* (データ比較, `row-compare`); the outcomes of a row are the Migration check's (一致, 不一致, 欠落, 複数該当, 判定不可).
- **One line at the top, never two**: the window has no title bar of the system, and the head of the page is its title bar (`App.jsx` `Head`). It drags the window (`data-tauri-drag-region="deep"`: anywhere on it but its buttons; a double click maximizes and restores), and leaves the room of the buttons of the window: on Windows the page draws them at its right end (`WindowButtons` of the kit: minimize, maximize or restore, close, as Windows draws them; close goes through the same question as the system's would), on macOS the system keeps its own over its left end (`titleBarStyle: Overlay`). The window is made in `main.rs` (`window_make`), not in `tauri.conf.json`, as the two systems are told different things: on Windows no frame (`decorations: false`; it is still resized by its edges and keeps its shadow, and maximized it fills the work area exactly), on macOS the title hidden and the buttons placed in the middle of the head.
- The window itself (`app/src-tauri/src/main.rs`) is one command, `api_call(name, param)`, run apart from the window so an api asking a database never holds the page; the system's dialogs choose a file or a folder, a folder is shown in the file manager. Closing the window while an action goes asks first.
- **The content policy of the window lets the page's own styles through** (`tauri.conf.json` `security`: `style-src 'self' 'unsafe-inline'` with `dangerousDisableAssetCspModification: ["style-src"]`). Material UI writes its styles into the page as it draws; Tauri adds a nonce to every source list of the policy, and a browser that sees a nonce ignores `'unsafe-inline'`, so without the second key every style is refused and the page comes up bare (found on the Windows build, which is why that build is looked at: [Tests](#tests)). Scripts keep the nonce: nothing but the page's own script runs.
- **In a browser** (the page developed, or looked at by a test): `chkexec serve` answers the same apis over http (`?backend=http://127.0.0.1:45410`), and a path is typed where the system would be asked; `chkexec serve --config DIR` starts it as the window beside that config folder would start.

## The apis

**Every capability is an api of the core** (`api.rs` `Api::call(name, param)`), answering `{ code, message, data }` ([Answers](dmt_impl_api.md#answers)); the window and the command line are clients and add no logic.

| | |
| --- | --- |
| the tool | `app/info`, `format/list` (the lists of the input format as this tool reads it) |
| the plan | `plan/open { path }`, `plan/choose { kind, id, version? }`, `plan/close` |
| connections | `connection/add { side, path \| carried }`, `connection/remove { id }`, `connection/option/set { id, workerPerConnection?, rowsPerRequest? }` (auto \| a number), `connection/secret/set { id, secret }`, `connection/test { id }`, `connection/signin/start { id }`, `connection/signin/poll { id, deviceCode }` |
| the setup | `setup/get` (the plan read and chosen, the connections of each side, the config folder: `config`), `output/check { path }` (what a folder is to a run: `new`, `empty`, `taken`, or a `run`, of this plan or not) |
| the config folder | `config/state`: the folder found at launch, `{ dir, file, from: option \| environment \| beside, state: fixed \| wrong, mode, description, plan: { file, id, version }, connection: file \| demonstration, connectionFile: { source, target }, problemList, runFolderExample }`; null: none ([The config folder](#the-config-folder)). In its mode the apis changing what it fixes are refused (`-4`, saying the folder): `plan/open`, `plan/choose`, `plan/close`, `connection/add`, `connection/remove`, `connection/option/set`, `run/start` with an `outDir`, `demo/start` (but by a folder of the demonstration), `demo/leave`; a folder that is wrong refuses `run/start` |
| a run | `run/start { outDir?, workerCount? }` (made, or gone on with; `outDir`: none in the mode of a config folder, where each run is a new folder of it; `workerCount`: fewer workers than the connections carry, the command line's `--workers`), `run/state`, `run/action/start { order? }`, `run/action/stop`, `run/rows { order, outcomeList?, offset?, limit?, isSideBySide? }` (`isSideBySide`: the page of rows side by side too, `sideBySide`: `rust-common/check` `sides.rs`, of the action as its result says it), **`run/row { order, row }`** (one row whole: its line, and the row of the source and the rows of the target read again now through the connections of the run (the first account of each side), the two tables held against the databases first as an action run holds them, every column each has there and a row answers, each pair judged again: `rust-common/check` `row.rs`, the Migration check's `check/exec/row`, [A row whole](chk_impl_ui.md#a-row-whole); a database not reached said, `readWhy`), `run/close` |
| a folder examined | `examine/open { path }`, `examine/rows { order, … }`, `examine/row { order, row }` (one row whole as its line holds it: a folder reaches no database; the columns as the plan kept in the folder describes them), `examine/close` |
| the export | `export { from: run \| examine, format: xlsx \| json, path, language? }` |
| a pack | `pack/check { path }`: a pack held against its lock, nothing else read of it (its `integrity`, [The plan file](#the-plan-file)) |
| the demonstration | `demo/start`, `demo/leave`, `demo/state`, `demo/clean`, `demo/config-sample { path }` (a config folder of the demonstration written: [The sample](#the-sample)) (feature `demo`: [chk_impl_exec_tool_demo.md](chk_impl_exec_tool_demo.md#apart-from-everything-else)) |

## The command line

`chkexec` (`core/src/bin/chkexec.rs`): for the tests and for whoever develops the tool; it is not delivered.

```sh
chkexec call <api> [json]                       # one api, its answer printed
chkexec run --plan pack.zip --source legacy.yaml --target cloud.yaml --out DIR \
            [--version N] [--plan-id ID] [--workers N] [--secret-source password=…] [--secret-target clientSecret=…] \
            [--export result.xlsx] [--language ja]    # a plan run whole, action after action; run again, it goes on
chkexec examine DIR                             # an output folder held against its plan
chkexec export DIR --out FILE [--format xlsx|json] [--language ja]
chkexec pack-check FILE                         # a pack held against its lock, its integrity as JSON (ends 1: locked and changed since)
chkexec config-sample DIR                       # a config folder of the demonstration written into DIR (one holding no config.yaml)
chkexec serve [--port 45410] [--config DIR]     # the apis over http, for the page in a browser (feature dev-server); a config
                                                # folder as the window finds one: DIR, else CHK_CONFIG_DIR, else config/ beside chkexec
```

## Building and delivering

```text
Cargo.toml               the Cargo workspace of every Rust program of the repository (its build: target/)
rust-common/             what it shares with them: base, logic, etl, driver, pack, check (dmt_impl_rust.md#rust-common)
rust-check-exec/
  core/                  the crate chkexec: the library (its apis, the engine, the output folder) and the command line
  app/
    package.json         the page's libraries, the Tauri command line (@tauri-apps/cli)
    frontend/            the page (vite, react, Material UI, the kit of react-comp-misc)
    src-tauri/           the window: Cargo.toml, tauri.conf.json, capabilities/, src/main.rs
    script-build/        locate.js (where react-comp-misc is), run-build.js (mac, win, config-sample)
    build/               what a build leaves: mac/MigrationCheckExec.app, win/MigrationCheckExec.exe,
                         config-sample/config/ (the sample of a config folder) (out of git)
  tests/                 the tests against the Migration check and the mock Web API (python)
```

| | |
| --- | --- |
| needs | Rust (rustup, the stable toolchain), node, and react-comp-misc's checkout (`CHK_REACT_COMP_MISC`, else `{workspace}/2025/react-comp-misc`); neither python nor react-doc |
| develop | `launch-dev chk-exec`: the window over the page of vite (`cd rust-check-exec/app && npm install && npm run dev`, 45411). `launch-dev chk-exec-app`: in a browser, the core answering over http (`cargo run -p chkexec --features dev-server --bin chkexec -- serve`, 45410) and the page (`npm run dev:frontend`, `http://localhost:45411/?backend=http://127.0.0.1:45410`) |
| `node script-build/run-build.js mac` | `tauri build`: `build/mac/MigrationCheckExec.app` |
| `node script-build/run-build.js config-sample` | **the sample of a config folder** ([The sample](#the-sample)): `chkexec config-sample` run on this machine (`cargo run`), placed into `build/config-sample/config/`, a file of the same bytes keeping its time; `win` writes it too, after the exe |
| `node script-build/run-build.js win` | **the Windows executable built on macOS**: `tauri build --runner cargo-xwin --target x86_64-pc-windows-msvc --no-bundle`, then `build/win/MigrationCheckExec.exe`, **one file**. Needs the Rust target `x86_64-pc-windows-msvc`, `cargo-xwin` (which fetches the Windows SDK and CRT it links against) and LLVM (`clang-cl`, `llvm-rc`: `brew install llvm`; `lld-link`: `brew install lld`). The script finds `~/.cargo/bin` and the two of Homebrew itself: none has to be on the PATH of the shell |
| its icon | `app/icon/migration-check-exec/{YYYYMMDD}/` ([The icons](dmt_impl_build.md#the-icons)): the two databases of the migration check, and over them the mark of something run |
| on the machine | **the one file, and the WebView2 runtime of Windows** (part of Windows 11, and of Windows 10 kept up to date; else its installer from Microsoft). Nothing else: the C runtime it needs is the one of Windows 10 and later (no Visual C++ redistributable), the loader of WebView2 is inside the file. It keeps no data folder: nothing stands beside it |

Delivered to the test machine by `copy_to_dest-check-exec.py` (beside the repository, as every script naming that machine: [Delivering a build](dmt_impl_build.md#delivering-a-build-to-a-test-machine)), into `{destination}/rust/`, the folder of every tool of Rust, beside the Rust version of the app (whose delivery leaves its file there); and **a second time, with the sample of a config folder beside it, into `{destination}/check-exec-config-sample/`** (`MigrationCheckExec.exe`, `config/`): started from there it opens fixed by the sample, while `rust/` never gets a `config/` (the tool there would always open fixed; the script warns if one is there). The sample's files are sent as the exe is, when newer here; the runs written into its `config/` on the machine stay; `launch-dev chk-exec-win` builds and sends it alone, and `launch-dev dmt-win` with the rest of db-migration-tool (its build targets, then this tool); the tools named after it, only those: `launch-dev dmt-win check-exec` this tool alone, `launch-dev dmt-win migration-check check-exec` the two. The tool open on that machine holds its file: it is closed before a build is sent.

## Tests

| | holds |
| --- | --- |
| `cargo test -p chkexec demo` | **the whole of the tool run by its apis against the simulated databases of the demonstration**, needing nothing beside the crate: every action finds what the databases were made to hold, a page failed once makes its batch tried again ([Its test](chk_impl_exec_tool_demo.md#its-test)); a row of each outcome of each action read whole again (`run/row`: every column, judged as when it was checked), and of the folder examined (`examine/row`: the line, and why) |
| `cargo test -p chkexec config` | **the config folder**: one read (every key, a folder said first), every key wrong at once and each said, a file not there, a format later; the mode fixed-run made of the example of real connections (every change refused saying the folder, a secret typed still); a folder naming files that cannot be read (wrong, everything said, nothing runs); the name of a run's folder (its zone, sortable, two in a second); and a config folder of the demonstration (`demo::tests`): each *Start* a new folder of its time, an action run in each |
| `cargo test -p chkexec` | what is pure: values as texts, values compared, the operators, row filters, logic expressions, the format (a resource in its form, what is refused), a plan file and a pack (of `dmt.pack/1` and of the format before, a later one refused), a locked pack checked (intact; a file changed, added, taken out; `lock.yaml` gone; the lock line taken out of `pack.yaml`; the hash in `lock.yaml` edited), the plan as run and its hash, a plan compiled (what is left out, what is an error), a set of rows cut, an expression as sets of rows, the files of the output folder (a batch file that ended and one cut off, rows merged and listed, a folder held by one run at a time) |
| `tests/reference_test.py` | **the tool held against the Migration check itself**: an example (36 tables, about 7000 rows, migrated then changed on both sides) served as two mock Web APIs; a plan of the input format made of its migration check plan, with actions for everything else an action may say (rows found by an expression, lookups by their records, option sets by label, conditions of both sides, a set of rows, the operators, a row count with conditions); run by the Migration check and by `chkexec`; **every row of every action the same outcome, the same target row, the same differences, the same reason**. Then: an earlier version is another hash and its folder refuses the latest; databases that fail (batches failing, tried again, a run that gives up gone on with); a run killed three times and gone on with, a second run asked for its folder meanwhile refused; a folder examined, rows changed by hand and a result of another plan both told |
| `tests/run_folder_test.py` | **a folder the app prepared, run in the mode fixed-run and held against the Migration check** ([chk_impl_run_folder.md](chk_impl_run_folder.md#tests)); it needs the command line built with `--features dev-server` |
| `tests/ntlm_test.py` | the ntlm sign-in against a server that checks it as MS-NLMP says (the proof computed from the password it knows), signs in a connection and not a request: the run ends as without the sign-in, a connection signed in is used again, a wrong password and none are refused in words before anything is written |
| `tests/format_test.py` | the lists of the input format as this tool reads them against `input_format.py`; **a locked pack checked the same by both**: packs written by the Migration check's container (`pack_container.py`), unlocked, locked, then changed each way, checked by `pack_integrity` and by `chkexec pack-check`: the same answer, the hash of the pack and every problem in the same words |
| `app/frontend/tests/*.test.mjs` | every word of the page has its Japanese; what the core says of a rule is said in Japanese by its form; every component drawing a word is an observer, so it follows the language switched |

The python tests need the python of the backend (`backend/requirements.txt`) and the built command line (`cargo build -p chkexec --bin chkexec`). The page is looked at in a browser over `chkexec serve` (the setup, a run going, done, failed, stopped, complete, a folder examined; in Japanese and in English; the language switched in each: no word may keep the other one).

**The Windows build is looked at on a Windows machine, as it is what is delivered**, with the databases of the reference test reached through forwarded ports:

- the command line built for Windows (`cargo xwin build -p chkexec --bin chkexec --release --target x86_64-pc-windows-msvc`) runs the plan of the reference test whole: its output folder holds the same rows as the one written on macOS, action by action;
- **the window itself is driven**: started with `WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS=--remote-debugging-port={port}`, its page answers the debugging protocol of its WebView2, so a browser test (Playwright `connectOverCDP`) reads it, clicks in it and takes its picture, while the page talks to the core inside the same exe. What the system's dialogs choose is given by the api they lead to (`connection/add`); the plan file and the output folder are typed. The setup, the actions run one by one, a row opened, an export: its output folder again holds the rows of the reference.

## Its limits

What is left for later is in [dmt_impl_TODO.md](dmt_impl_TODO.md#migration-check-execution-tool). Known:

- **A database is reached through the Web API alone**, signed in by one of the six kinds above; an environment of a Microsoft account must be said by its url. NTLM is NTLMv2 without channel binding: a server requiring *Extended Protection* refuses it. The sign-in was tested against the server of `tests/ntlm_test.py`, not against a real AD yet.
- **A pattern of `replace` is a regular expression of Rust** (the crate `fancy-regex`), not of python: nearly every pattern means the same; one that does not compile is an error of the plan before the start.
- **What the core says is English** (why an action failed, what a plan was told, the reason of a row not judged as the tool wrote it); the page words in Japanese what it draws itself, the outcomes, the causes of a row not judged, how a column is compared, and a refusal whose form it knows (`JA_PATTERN_LIST`: a folder open in another window).
- The index of a target (rows found by a key or an expression) is kept in memory: a target of tens of millions of rows needs the memory for it.
