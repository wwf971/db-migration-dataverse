<!-- The Migration check execution tool: a small executable of its own (Rust, a Tauri window) that runs a migration check plan on production, one action at a time, and writes what it found into an output folder. What it is made of (the core, the window), the plan file and the plan as run (its hash), how a plan is compiled, connections and their secrets (several of a side: accounts of one environment), a run (its setup, an action: prepare, batches by workers, attempts, merge), what makes it hold on production, the config file beside the executable (config.yaml: the folders of connection files, of plan files and of results; every YAML file of them listed for a person to choose from, told by what it holds; where a run is written), a connection made in the tool, a folder prepared for the tool (its guide, its sample), an output folder examined (whether its results came from its plan), the export for people (Excel: one workbook or one a check item, side by side; where it is written), the window, the demonstration (chk_impl_exec_tool_demo.md), the apis, the command line, building and delivering, its tests. The output folder itself: chk_impl_exec_tool_output.md. Parent document: chk_impl.md -->

# The Migration check execution tool: Design

**The Migration check execution tool** (移行検証実行ツール; the executable `MigrationCheckExec`, its source in `rust-check-exec/`) **does one thing: it runs a migration check plan, one action at a time, and writes what it found into a folder.** It is meant for the production environment, where the [Migration check](chk_impl.md) itself (a workspace, plans being written, a python beside it) is more than is wanted: a person there chooses three things (a check plan, the connections of the two databases, an output folder), presses *Start*, and then presses one button per action. **What there is to choose from is plain YAML files in folders** a config file beside the executable names ([The config file](#the-config-file)): each under a name a person reads, each changed by hand when needed.

```text
the folder of plans                   the Migration check execution tool                    the folder of a run
  plan files (yaml), any names  ──▶   1 the plans listed, one chosen (and its version)      check-exec.yaml       the run
  (dmt.check-input/1)                   compiled: errors stop it, what is left out is said  plan/                 the plan, frozen
the folder of connections             2 the connections listed, those of each side ticked    action/001_data_…/
  connection files (yaml)       ──▶     (several: accounts of one environment)                 result.yaml         the truth of an action
  (dmt.resource/1)                    3 the output folder (the config file's)                  rows.jsonl          every row it read
                                      Start: who each connection is; the plan frozen
                                      then, a press an action:                                 temp/b…_t…_w….jsonl one worker, one batch,
                                        prepare · batches by workers · merge           ──▶                         one attempt
                                      Export: the results as one file (xlsx, json)          log/run.jsonl
```

| | |
| --- | --- |
| **It holds nothing.** | What it knows while its window is open is in memory: the plan read, the connections, the secrets typed. What it writes, it writes under the output folder (the one its config file names, or one a person chose), each run into a folder of its own ([Where a run is written](#where-a-run-is-written)), and no secret ever; **the one file it writes elsewhere is a connection a person makes in it**, into the folder of connections ([A connection made here](#a-connection-made-here)). Closed, nothing of it is left but that folder. The one thing it puts in the temporary folder of the system is the pack of the demonstration, removed when the demonstration is left and when the window closes, and on demand ([Its temporary files](chk_impl_exec_tool_demo.md#its-temporary-files)); the window's WebView2 keeps its own profile (its cache) in the folder of the app's data (Windows: `%LOCALAPPDATA%\com.wwf971.migration-check-exec`) |
| **It runs what the Migration check runs.** | A check action means here exactly what it means there ([chk_impl_action.md](chk_impl_action.md)): the same rows read, found and judged the same way. The two are held together row by row by a test ([Tests](#tests)) |
| **It is small on purpose.** | One window, three faces (the setup, a run, an output folder examined), no side panel, no tree, no setting beyond what a run is made of. Every control more is a slip more on a production machine |
| **Its backend is Rust.** | No python, no node on the machine: one executable. The core is a library of its own with a command line; the window adds no logic |

**What it is not.** It writes no plan and changes none (Migration check input does), it keeps no executions and derives none (the Migration check does), it reads no database but through the Dataverse Web API (the local database of the rehearsals is the other tools'), and it never writes to a database.

**Two things are called so, and they are not one.** A *migration check execution* (`check-exec` in the ids, paths and apis of the Migration check: [The execution](chk_impl.md#the-execution)) is a resource of a workspace: a plan frozen and run there. This tool is an executable; its folder in the repository is `rust-check-exec/`, its crate `chkexec`, and what it writes is an output folder (`dmt.check-exec-output/1`), which is no resource of any workspace.

**What a check action means is shared** with every Rust program of the repository (`rust-common/`, [dmt_impl_rust.md](dmt_impl_rust.md#rust-common)): the tool's own code is `rust-check-exec/core/` (the crate `chkexec`), which names the shared parts under the names they always had (`chkexec::compile`, `chkexec::driver`). Paths below are from the root of the repository, or from `rust-check-exec/`.

| part | where | |
| --- | --- | --- |
| the plan file read; the plan as run and its hash | `rust-common/check/src/format.rs`, `plan.rs` | [The plan file](#the-plan-file) |
| a migration check plan of the app read as a plan file | `core/src/check_plan.rs`; `rust-check/src/plan_input.rs` (the crate `dmt-check-tool`: the resolver of the Rust version of the app) | [A plan of the app](#a-plan-of-the-app) |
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
| the config file beside the executable: found at launch, the folders it names, where a run is written | `core/src/config.rs`, `api.rs` (`config_load`, `output_root`), `app/frontend/src/view/Config.jsx` | [The config file](#the-config-file) |
| what the folders hold: every YAML file read and told by what it says | `core/src/library.rs` | [The folders listed](#the-folders-listed) |
| a connection made in the tool, written as a connection file | `core/src/connection_new.rs` | [A connection made here](#a-connection-made-here) |
| a folder prepared for the tool | `api.rs` (`folder_create`), `app/frontend/src/view/FolderGuideDialog.jsx` | [A folder prepared](#a-folder-prepared) |
| the demonstration: an example plan run against databases simulated inside the tool; apart, a client of the apis | `core/src/demo/` (feature `demo`), `app/frontend/src/demo.js`, `view/Demo.jsx` | [chk_impl_exec_tool_demo.md](chk_impl_exec_tool_demo.md) |

## The plan file

**The check plan file is what Migration check input writes** ([chk_impl_input_format.md](chk_impl_input_format.md)), in the format `dmt.check-input/1`, read here by a second reader of the same format (`format.rs`: `resource_check` puts a resource in its form and refuses what no list of the format holds, as `input_format.py` does):

| file | what it holds |
| --- | --- |
| **a pack** (`.zip`, `dmt.pack/1`: [dmt_impl_pack.md](dmt_impl_pack.md); a pack of Migration check input written before, `dmt.check-input-pack/1`, the same layout, read the same) | plans kept in versions, single plans with the actions they name, the option set mappings their rules go through (`{kind}/{id}.yaml`); and whatever else was put into it, which this tool leaves where it is (scopes, things of plugins, databases), but **the connection files it carries** (`resource/connection/{key}.yaml`), offered where a connection is chosen |
| **a plan file** (`.yaml`) | one plan kept in versions (`versioned-plan`): it holds its actions whole. A single plan alone is refused: its actions are files of their own, in a pack |
| **a migration check plan as the app keeps it** (`.yaml`: `dmt.resource/1`, kind `check-plan`, what the app's *Export… › YAML files* writes of a plan) | the plan document of the app (`dmt.check-plan/3`): its tables, its option sets and its actions. **Read as a plan of one version** ([A plan of the app](#a-plan-of-the-app)) |

- **A file holding several plans asks which one is run; a plan kept in versions, which version** (the latest when nothing is said). A version still being written in the input tool (not kept as it is) is said so where it is chosen: what is run on production is usually a version that was kept.
- **Read entry by entry, as a pack is everywhere**: a file of the pack the format refuses is said with why and the others are read; a pack of a later format is refused whole, saying to update the tool. `pack.yaml` is read for its format, its name and its lock (`entryList`, the order a person put the entries in, chooses nothing here: the plans are offered as said above); `lock.yaml` is the container's, never an entry.
- **A locked pack is checked as it is read, as every tool reading a pack checks it** ([The check](dmt_impl_pack.md#the-check); `pack_lock.rs`, the same rules and the same words as `pack_integrity` of the Migration check, held against it by `tests/format_test.py`): every file of the zip hashed, held against `lock.yaml`. Its answer is `integrity` of the plan file (`plan/open`, `setup/get`: `plan.file.integrity`): `{ isLocked: false, packHash }` of an unlocked pack, `{ isLocked: true, isIntact, packHash, packHashLocked, lockTime, problemList }` of a locked one, null of a plan file (`.yaml`, no pack). **Locked and intact**, the setup says it quietly under the file: *Locked {time} · hash {the first 12 characters}*, with a lock, the whole hash under the pointer and copied by a click. **Locked and changed since**, a red warning above everything else shown of the plan: *This pack was locked {time} and has been changed since: {problems}. What it holds is not what was locked.* **A warning, never a refusal**: the plan is read, chosen and run all the same, and the run keeps it: the manifest of its output folder says the integrity of the pack it was made of (`plan.file.integrity`), and of a pack changed since it was locked the same sentence stands first among its problems, at the level *error* (`problemList`, where *plan file*), so the export says it too (its summary: when it was locked, the hash of the pack, what changed). The head of the run, and of an output folder examined, say it as the setup does.
- **`tests/format_test.py` holds the lists of the format as this tool reads them against the format's own** (the kinds, the ways of comparing, the operators of a step with their parameters, the conditions of a filter, the options of a plan): a value added to the format that this tool does not read fails there.

### A plan of the app

**A check plan exported from the app as one YAML file is run as it is written** (`core/src/check_plan.rs` `plan_file_open`; `rust-check/src/plan_input.rs`), so a person hands a plan on by exporting it and putting the file into the folder of plans, nothing made in between. The tool resolves the document with the resolver of the Rust version of the app (`dmt-check-tool` `plan_resolve`, over a workspace holding nothing: nothing is written to a disk) and writes its actions in the format of the input, **exactly as the app's *For the execution tool…* writes them** (`plan_input.rs` is the second writing of `check_run_folder.py` `action_format`; `tests/plan_resource_test.py` holds the two together: the same hash of the plan, of every action).

| | |
| --- | --- |
| its id, its name | the last part of its path in the workspace (`itemList[0].pathList[0]`), else its `key`, else its name; its name, description and note as the document says them |
| its version | one, number 1, kept as it is (`isLocked`), of the time the file was written (`written.time`, else `timeCreated`): exported again, it is another hash |
| its sides | named by the databases its parameters were bound to (`needList`), else `source`, `target`: **which database each is, is said by the connections ticked** |
| an id the format has no word for | made one (`act_firstarea` → `act-firstarea`), unique |
| its results | under the folder its file says (`outputFolder` at its top), else its name, as of any plan file |
| **what the file alone cannot say is left out, and said** (depend by name, tolerate what is not found) | an action taking its rules from a table map of a migration plan (the file does not hold the migration plan: *Localize…* in the app copies them into the plan), one whose plan says something wrongly (the app would not run it either), one of another pair of databases than most, one switched off, one going through a step the tool lacks: each in the list of what is left out, with why (`leftOutList` of the file, of the plan chosen, of the manifest of a run, of its export), the others run. A rule lacking what it needs (a mapping of a migration plan, an option set, a table referred to) is *not compared*, with why |
| refused whole | a file of another format, one holding no plan, one of which nothing can be run: listed as not readable, with why |

The list marks such a plan (*app plan*; `source: check-plan` of its file) and says how many of its check items are left out.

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

**A connection is a connection file of the other tools** ([dmt_impl_file.md](dmt_impl_file.md): `dmt.resource/1`, kind `connection`, what *Export…* writes on the page of a connection; or one a pack carries). **The tool takes no secret from a file a person chooses from elsewhere**: the items of a connection never hold one, and the secrets a file exported with them carries beside its items (its `secret` block: [The secrets of a connection](dmt_impl_pack.md#the-secrets-of-a-connection)) are left in it. **The connection files of the folder the [config file](#the-config-file) names are the exception**: who prepared the folder put the passwords into them so that nobody types them ([chk_impl_run_folder.md](chk_impl_run_folder.md#what-each-side-is-reached-through)), or ticked so when the connection was made in the tool, and they are used (the list says of each file that it carries them, never what they are). Either way **they go nowhere else**: the copy of a connection file kept in the output of a run is written without them (`connection_file_open`, `text_without_secret` of rust-common `driver/src/connection.rs`), and no api answers one. What a connection needs beside its file is typed where it is chosen and kept in memory until the window closes:

| `auth.kind` ([Authentication](dmt_impl_connection.md#authentication)) | asked here |
| --- | --- |
| `none` | nothing |
| `bearer` | the token |
| `basic` | the password |
| `ntlm` (on-premises AD) | the password. The handshake is made on the connection a request was refused on (negotiate, the challenge of the server, authenticate: `driver/webapi.rs` `ntlm_handshake`, the messages by the crate `ntlmclient`), and that connection is signed in from then on; each worker has a connection of its own |
| `oauth-client-credentials` | the client secret; the token is asked again before it expires and after a 401 |
| `entra-user` | the password, or *Sign in…*: a code typed on Microsoft's own page (the device code flow), which leaves a refresh token in memory |

- **A side takes one connection, or several: a pool made for the run.** Each is an account, and the workers of a run are spread over them ([Workers](#workers)); nothing is made for it but the ticks. **Several of one side must reach one environment** (`library.rs` `environment_key`: the url without its ending and whatever its case; `api.rs` `environment_problem`): two urls that differ are said under the side, in red, and *Start* is greyed out saying so. **They need not sign in the same way** (an account of the on-premises AD beside an app of Entra, when both reach the one database): what makes them one pool is where they reach. At *Start*, when every connection answered who it is, **the organization each answers for is held together too** (`OrganizationId` of WhoAmI): accounts of one side answering for two organizations are refused before anything is written (*the connections of the target reach two environments: …*).
- **A connection of the method `local`** (the local database of the rehearsals) **is refused, saying so**: this tool reaches a database through the Web API alone. A file holding a secret in clear is refused, as everywhere. A connection naming no url of a database (an environment not chosen yet) is refused: the file must say the url.
- *Test* asks who the connection is (WhoAmI) and shows the user id and the version of the database; *Start* asks every connection again before anything is written.
- The transport: a request is asked again while it fails for a reason that passes (the network, 429 waiting `Retry-After`, 5xx backing off), at most `retryMax` times (the option of the connection, 4); the proxy and the certificates are the system's (Windows: its certificate stores). **The proxy is applied as the system applies it** (`apply_system_proxy` of rust-common `driver/src/webapi.rs`, for the requests to a database and for the sign-in of Entra alike: [dmt_impl_connection.md](dmt_impl_connection.md#the-proxy-of-the-system)): a database on this machine (a loopback address) is never asked through a proxy, as Windows itself never sends one to a proxy, nor is a host the system says is reached directly.

## A run

**A run is a plan as run, the connections of its two sides and an output folder** (`engine.rs` `Run`). It is made by *Start*, and from then on worked one action at a time.

### The setup

| what a person sets | rule |
| --- | --- |
| the check plan | **chosen from the list of the plan files** of the folder the config file names ([The folders listed](#the-folders-listed)), or a file from elsewhere (*Another file…*, listed with them while the window is open); with several plans or versions in a file, which one ([The plan file](#the-plan-file)) |
| the connections of the source, of the target | **put under the side from the one list of the connections** ([The connection files](#the-connection-files)): by the button of its row (*Source*, *Target*), or dragged there; one put under a side is no longer in the list, taken out (its cross, or dragged back) it is. A file from elsewhere or a new connection joins the list (*A file from elsewhere…*, *New connection…*: [A connection made here](#a-connection-made-here)); the secret of each, unless its file carries it |
| the output folder | the one the config file names, **shown** filled in (another may be typed), **fixed** (shown, not changed) or **hidden** (not shown): `outputFolderField`. Under it a run is a new folder ([Where a run is written](#where-a-run-is-written)). With no config file: a folder a person chooses, **empty, or not there yet**; one holding something else is refused; one holding a run of the same plan is gone on with ([Gone on with](#gone-on-with)) |
| how much each connection carries | on its card: the batches at once as its account and the rows a request reads, each auto or a number ([Workers](#workers)); the batches at once of the run follow |
| what is run | under the plan chosen, a state of two sides: **every check item** (in turn, each when asked for: what the tool starts with) or **one check item**, chosen from the list of those that run ([One check item alone](#one-check-item-alone)) |

*Start*: every connection is asked who it is; then the folder is made and **the plan is frozen into it**: the file as it was given (byte for byte), the plan as run (what the hash is the hash of), the connection files (never their secrets), and the manifest of the run ([chk_impl_exec_tool_output.md](chk_impl_exec_tool_output.md#the-manifest)). Nothing is written before every connection answered.

### One check item alone

**A check item can be run without the others, and what is written of it then goes into a folder of its own** (*What is run › One check item* on the first page, `store.runWhat`, `view/SetupView.jsx` `RunWhat`; `run/start { actionId }`).

| | |
| --- | --- |
| **what it is** | **a run like any other, holding that check item and no other**: the plan frozen into it whole (so its hash is the plan's, and the folder is examined and exported as every run's), its manifest listing the one action and saying which one of the plan it is (`only: { id, order, count, name, isInItemFolder }`: [the manifest](chk_impl_exec_tool_output.md#the-manifest)). In the run it is the first and only action (`order: 1`, as the engine counts); **shown everywhere under its place in the plan** (`3 / 5`, *Run action 3*, the name of its workbook: `store.js` `orderShownOf`, `countShown`), with a chip in the head saying it is run alone |
| **where** | `{folder of the check item}/{time of the run}`. The folder of the check item is **the one it names in its plan file** (`outputFolder` of the action, or `actionOutputFolder` of the file: [Where a run is written](#where-a-run-is-written)), else **a folder of its own in the folder of the plan, named by its place and its name** (`03.取引先担当者`: `api.rs` `only_dir`). The third step of the first page says which, and the whole path, before anything is started (`output/check { actionId }`) |
| **its workbook** | written as it ends, as ever, **into the folder of the check item, beside the folder of its run** (`{time}_{NN}_{name}.xlsx`, `NN` its place in the plan), whether the folder is one it names or the default one |
| **started** | *Run this check item* starts the run and the check item at once: choosing it was asking for it. Its folder is new each time, so one check item is run again and again without one run touching another |
| **gone on with** | one left before it ended is offered on the first page as the last run **of that check item** (`output/check { actionId }` `lastRun`: the last run there whose manifest says the same `only.id`; a run of every check item is never offered for one, nor the other way round); gone on with, it is what its manifest says it is (`run/start { runDir }` reads `only`) |

The other check items are not touched and not needed: nothing is read of a run of them all. What a check item run alone finds is what it finds among them all (held by `tests/run_folder_test.py`, step 7).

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

## The config file

**A file named `config.yaml` beside the executable names the folders the tool works in** (`core/src/config.rs`; the mechanism, which the other tools of db-migration-tool will take: [A config file beside the executable](dmt_impl_config.md#a-config-folder-beside-the-executable)): one folder of connection files, one of check plan files, one of results. Found at launch, the tool lists what those folders hold and a person chooses; none there, a person chooses each file through the system's dialogs, as ever. **Nothing is a pack and nothing is named by an id**: every file is a YAML file under a name a person gave it, opened and changed by hand when needed.

```text
{folder of the executable}/
  MigrationCheckExec.exe
  config.yaml                       which folders (dmt.check-exec-config/2)
  01.コネクション/                    connectionFolder: connection files, under any names
    移行元-本番.yaml
    移行先-本番-A.yaml
  02.検証計画/                        planFolder: check plan files, under any names
    検証計画-マスタ-郵便番号.yaml
  03.アウトプット/                    outputFolder: the results
    01.マスタ比較/郵便番号/            the folder of a plan: the one its plan file says, else its name
      20261222_20152300+09/           a run: a new folder each Start, named by its time
```

```yaml
format: dmt.check-exec-config/2        # always this line; a later number is refused, saying to update the tool
description: "移行リハーサル（本番相当環境）"   # optional: what the folder is for, shown under the head
connectionFolder: "01.コネクション"      # the folder of the connection files
planFolder: "02.検証計画"               # the folder of the check plan files
outputFolder: "03.アウトプット"          # the folder the results are written under
outputFolderField: shown               # the output folder on the first page: shown | fixed | hidden
excelSameCell: value                   # a cell with nothing wrong in an exported workbook: value | equal
autoExcel: true                        # a workbook of each check item written as it ends: true | false
```

| | |
| --- | --- |
| **every path is relative, or whole** | relative to the folder of the config file (`01.xxx`, `sub/folder`, `../shared`), or a whole path (`D:\work\output`): `config.rs` `path_of`. The same holds for every path a person types in the tool (the output folder, where an export goes): relative to the folder of the config file, else of the executable |
| **where it is looked for** | at launch, the first found: `--config PATH` of `chkexec serve` (the file, or its folder); the environment, `CHK_CONFIG` (the window too); `config.yaml` beside the executable (`std::env::current_exe`; on macOS beside the `.app`). *Work in another folder of the tool…* (the menu of the head) follows another one from then on (`config/open`) |
| **what must be said** | `connectionFolder` and `planFolder`; `outputFolder` when `outputFolderField` is `fixed` or `hidden` (a folder nobody may choose must be named: `output-needed`), else it may be left out and a person types one |
| **a config that is wrong** | never a crash: a red line under the head says the file and each thing wrong with it, worded by its code (`setup/get` `config.problemList`: `{ code, key, value, detail, message }`, `view/Config.jsx`; `config-missing`, `config-unreadable`, `format-missing`, `format-other`, `format-before` (a config folder of the earlier format: said, with what replaced it), `format-later`, `key-unknown`, `key-missing`, `path-empty`, `folder-absent`, `folder-is-file`, `field-unknown`, `same-cell-unknown`, `auto-excel-unknown`, `output-needed`); nothing runs (`run/start` refused, *Start* greyed saying why) until the file is put right. The folder of results need not be there: it is made by the first run |
| **written by** | the tool's guide ([A folder prepared](#a-folder-prepared)), the app (*Export › For the execution tool…*: [chk_impl_run_folder.md](chk_impl_run_folder.md)), or a person: every key stands under two lines saying what it is, in English and Japanese (`config.rs` `config_text`; the app writes the very same text) |

**The earlier config folder is gone** (`config/config.yaml` of the format `dmt.check-exec-config/1`: a plan as a locked pack, the mode `fixed-run` in which nothing could be chosen): a person now chooses among what the folders hold, and what must not be chosen otherwise is said by a key (`outputFolderField`).

### The folders listed

**Every YAML file of the two folders is read, and what it is, is told by what it says, never by its name** (`library.rs` `library_scan`; folders inside them too, a few deep; read again by *Refresh*, `library/scan`):

| a file | listed as |
| --- | --- |
| a connection file (`dmt.resource/1`, kind `connection`) | a connection: its name, its url, how it signs in, whether its file carries its password (`secretKept`: the names alone) |
| a check plan file (`dmt.check-input/1`: a plan kept in versions), and a migration check plan as the app keeps it (`dmt.resource/1`, kind `check-plan`: [A plan of the app](#a-plan-of-the-app)) | a plan: its name, its versions, how many check items (and how many are left out); a file holding several is a row each |
| one that was meant to be one of them and cannot be read | under the lists, with why (*unreadable*) |
| anything else, and a file of the other kind (a plan in the folder of connections) | under the lists, with what it says it is and why it is not listed (*other*; `misplaced`) |

Nothing is kept of a file but what is shown: a plan chosen is read again from its file (`plan/open`), a connection ticked from its own (`connection/add`), so what was changed by hand since is what runs.

### Where a run is written

```text
{outputFolder}/{folder of the plan}/{time of the run}
03.アウトプット/01.マスタ比較/郵便番号/20261222_20152300+09
```

- **The folder of the plan** is the one its plan file says (a key `outputFolder` at the top of the file, beside its name: a path relative to the output folder, or whole, with [placeholders](#placeholders-of-a-path)), else its name made a folder name, else its id (`config.rs` `plan_dir_of`). The key is of a plan file alone: the format of the input does not hold it, and the tool reads it beside the resource (`rust-common/check/src/plan.rs` `PlanFile.output_folder`).
- **The folder of a run** is the local time it starts, to the hundredth of a second, with its zone, sortable (`20261222_20152300+09`; `+0530` of a zone not of whole hours; `_2` after one started in the same hundredth: `run_folder_name`, `run_folder_new`). **Runs never meet**: each *Start* is a new folder. The third step of the first page says where a run started now would be written, and of the last run of the plan there offers *Go on with it* when it is not complete (`output/check`: `lastRun`; `run/start { runDir }`).
- With no config file the folder a person names is the folder of the run itself, as ever.
- **A check item may name a folder of its own for what is written of it for people** (a key `outputFolder` of the action in the plan file, beside its name; or, for every check item naming none, `actionOutputFolder` at the top of the file: relative to the output folder, or whole, with [placeholders](#placeholders-of-a-path); `PlanFile.action_output_list`, `action_output_folder`): the workbook written as the item ends goes there ([Written as a check item ends](#written-as-a-check-item-ends)), so each check item gathers its workbooks run after run in a folder of its own. The folder of the run itself stays one (its results are held together by it). Like the plan's, the key is of a plan file alone: the format does not hold it, it is nothing of the plan as run and changes no hash; of a plan of the app it is read from the action as written there.

### Placeholders of a path

**A folder a plan file says may hold placeholders, filled in when a run starts** (`config.rs` `path_expand`): the folder of the plan (`outputFolder`), the folder of a check item (`outputFolder` of the action), and the folder the plan file says once for every check item naming none of its own (`actionOutputFolder`, beside `outputFolder`: with placeholders, a folder each).

```yaml
outputFolder: ${index:02}.${name}                    # 01.マスタ比較: the plan by its place in the list and its name
actionOutputFolder: ${plan}/${index:02}.${name}      # マスタ比較/03.郵便番号: every check item, a folder each
versionList:
- plan:
    actionList:
    - id: act-zip
      name: 郵便番号
      outputFolder: 特別/${run}/${targetTable}        # this one elsewhere: by the run and its target table
```

| | |
| --- | --- |
| **written** | `${name}`; a number takes how many digits it is written with, zeros before it: `${index:02}` → `03`. Read the same: `${index:2}`, `${index:02d}`, `${index%2d}`, `${index%02d}`. It needs no quotes in YAML |
| **of a plan** (`plan_var_list`) | `${index}` its place among the plans listed on the first page (those of the folder in their order, then those chosen from elsewhere; a plan not listed: 1), `${name}` (also `${plan}`), `${id}`, `${version}` |
| **of a check item** (`action_var_list`) | `${index}` its place among the check items that run, `${name}`, `${id}`, `${kind}` (`row-compare`, `row-count`), `${sourceTable}`, `${targetTable}` (their logical names), `${plan}`, `${planIndex}`, `${version}`, `${run}` (the name of the folder of the run: its time) |
| **a text** | is made a folder name where it stands: what no file system takes is written `_`, so a name holding a slash makes no folder more |
| **wrong** | a name that is no placeholder there, digits asked of a text, a number of digits that is none, a placeholder not closed: said with what there is, where a run started now would go (`output/check`: under the output folder on the first page, and where *Start* is greyed out), and by `run/start`, before anything is written |

**The place of a plan in the list changes when files are added before it**: `${index}` of a plan suits a folder whose plan files are numbered themselves. The app writes the same placeholders and refuses one the tool would not fill in (`check_run_folder.py` `placeholder_check`; the two lists are held together by `tests/format_test.py` over `placeholder/list`).

## The connection files

**The connections are listed once, in a place of their own, and put from there under the source or under the target** (`view/SetupView.jsx` `DatabaseStep`): the connection files of the folder, those chosen from elsewhere, those a plan file carries. A connection file stands under one side at a time (`connection/add` refuses it under the other: taken out there first; a copy of its file is another connection, for a check of a database against itself).

| | |
| --- | --- |
| **read again** (*Refresh*, `library/scan`) | a file added to the folder is listed; **one that is gone, or is no connection file any more, is taken out of its side too** (`slot_gone_drop`; said: `goneList`), as a run would otherwise use what is no longer there |
| **what is done to one** (its menu ⋯, the same in the list and under a side) | *Rename…* (its name and the name of its file), *Edit…* (its database, the version of the Web API, how it signs in: the dialog of a connection, opened for its file), *Copy…* (a second connection file of the same, under another name: what its file keeps to sign in with goes with it), *Delete…* (asked first; its file removed, and it is taken out of its side; one chosen from elsewhere is only taken off the list). Greyed out, saying why, of a connection a plan file carries (it has no file of its own) and while a run is open |
| **its file written again** | whole, by the tool's own writer (`connection_new.rs` `file_text`): its key and what it keeps to sign in with are kept, what a person wrote around its values by hand is not. The connection under a side follows its file: read again from where it is now, what was typed for it kept (`api_connection.rs` `slot_follow`) |
| **no secret is answered** | `connection/file/get` says which secrets a file keeps, never one of them; a test of a file being changed uses what its file keeps for what is not typed (`connection/draft/test { path }`) |

**The version of the Web API** a connection asks its database in is said in its file (`apiVersion`, 9.2 when not said) and shown with it (a chip, when it is not 9.2). **A database on premises often answers an earlier one**, and a connection saying a later one fails at every request. So a test that fails for no reason of the sign-in or of the network asks the other versions in turn (`api_version_probe` of rust-common `driver/src/webapi.rs`: 9.2, 9.1, 9.0, 8.2, 8.1, 8.0, WhoAmI), and **the one the database answers is said with the refusal, taken by one press** (*Use 9.1*: its file written again, tested again; `apiVersionFound` of the connection, of `connection/draft/test`).

## A connection made here

**A connection is made in the tool when none of the files is the one** (*New connection…* of the second step, `view/ConnectionNewDialog.jsx`; `connection_new.rs`): its name, the url of its database, how it signs in and as whom; *Test* asks the database who it is before anything is written (`connection/draft/test`). **It always names its database**: the url, typed; of a Microsoft account, **one of the environments the account sees**, asked of Microsoft as that account (*Find its environments*: with its user and password, or after *Sign in…*, a code typed on Microsoft's own page; `connection/draft/environment/list`, `connection/draft/signin/start | poll`) and chosen from the list, the only one there is taken at once; **when they cannot be asked, the url is typed all the same**. **The version of the Web API** stands with the rest (9.2 to start with; [The connection files](#the-connection-files)). **It is saved as the connection file the other tools write** (`connection/create`), into the folder of connections under a name of the person's own (the name of the connection when none is typed; never over a file there), or anywhere else through the system's dialog, and is listed at once. **Its password goes into the file only when the person ticks so**, said where it is ticked: in clear, for whoever has the folder; unticked, it is typed each time the tool is started.

## A folder prepared

**The tool prepares such a folder itself, step by step** (*Prepare a folder for the tool…* in the menu of the head; `view/FolderGuideDialog.jsx`, a questionnaire of four steps; `folder/create`): where it is, the names of its three folders (filled in by the language shown: `01.コネクション`, `02.検証計画`, `03.アウトプット`), how the output folder is shown and what a cell with nothing wrong says, then what will be made. It makes the folders and writes `config.yaml`; **the folder then misses only the tool itself**, and the plans and connections a person puts into it. It is never made over a folder that holds a `config.yaml`. The last page offers to work in it at once (`config/open`).

**The sample** (`chkexec folder-sample DIR`, the api `demo/folder-sample`) is such a folder with examples in it: the example plan of the demonstration as a plan file, two connection files of real kinds to write over (they reach nothing as they are). The build writes it (`build/folder-sample/`), and the delivery puts a copy of the exe into it ([Building and delivering](#building-and-delivering)).

## An output folder examined

**An output folder is read by nothing but its files, and held against the plan it says it came from** (`examine.rs` `folder_examine`; in the window, *Examine an output folder…* in the menu of the head, ⋯, in the setup). It needs no connection and no plan file: the folder holds the plan.

| level | what must hold |
| --- | --- |
| the plan | the plan as run kept in the folder hashes to what the manifest says; the plan file kept hashes to what it says; compiled again, it gives the actions the manifest lists, each of its hash |
| an action | its result says the hash of the plan and its own hash; its rows are the file the result says (their number, their sha-256) and as many lines as its batches read |
| a batch | each batch file still there says the plan and the action it was run for, ended done, and is the file its result says (its sha-256) |

**What does not hold is said, never mended** (`integrity.checkList`): a result of another plan, rows changed since their result was written, a batch file of another action. A folder whose every result came from its plan says so in one line. The same page as a run shows it, read only: the bar of the actions, each action with its counts and its rows.

### Exported for people

**The results of the actions are the truth; the export is a copy of them for people** (`export.rs`, the button *Export…* of a run and of a folder examined; the dialog: `view/ExportDialog.jsx`). It reads the output folder as it lies and computes nothing again.

| | |
| --- | --- |
| **what** | the check items ticked in the list of the dialog. **One not run yet is listed greyed out**, saying so: only what was run has a result. A run not complete is exported as far as it is, saying so |
| **Excel, one workbook** (`mode: combined`) | *Summary*: the run, its plan and hash, its sides, whether its results came from its plan; then a row a check item of the run (its state, its counts, a link to its sheet), then the actions left out. **A sheet a check item**: its rows that are not the same, **side by side** as the app writes them ([The rows as an Excel workbook](chk_impl.md#the-rows-as-an-excel-workbook); `rust-common/check` `sides_excel.rs`, `sides.rs`): the row of the source at the left, the rows of the target it found at the right, a cell that differs filled. A count comparison has no rows: its counts are its row of the summary |
| **Excel, a workbook a check item** (`mode: separate`) | each its own file, `NN_{name}.xlsx`: the summary of that one, and its sheet |
| **a cell with nothing wrong** (`sameCell`) | `value` (the default): what it holds, as the run kept it ([The rows of an action](chk_impl_exec_tool_output.md#the-rows-of-an-action): `same`); `equal`: ＝. Chosen in the dialog; what it starts with is the config file's `excelSameCell`. A run made before the values were kept says ＝ in either |
| **JSON** | one value (`dmt.check-exec-export/1`): the run as examined, each action with its result and its rows that are not the same (100 000 an action at most, saying when cut) |
| **where** | **by default the folder of the run, nothing asked**: `export/{time}.xlsx` (or `.json`; of separate workbooks the folder `export/{time}/`), the time as a run is named, so no export replaces another; the tool then opens the folder with the file selected. *Elsewhere…* asks through the system's dialog (a file, or a folder of separate workbooks). A file there already is never written over |

*Show the folder* and *Export…* stand at the foot of a run always, so they are found where they were: **greyed out while an action is running**, saying why, as nothing is read of a folder being written.

### Written as a check item ends

**The workbook of a check item is written by itself the moment the item ends done, and this is how the tool starts** (`engine.rs` `auto_export`, `AutoExcel`; `export.rs` `export_item`): its summary and its rows that are not the same, the workbook *Export…* writes of one check item, in the language the page is shown in, a cell with nothing wrong as the config file says (`excelSameCell`).

| | |
| --- | --- |
| **on or off** | on to start with. The config file may say otherwise (`autoExcel: false`), and whoever runs the check ticks or unticks it on the first page, in the step of the output folder (`run/start { autoExcel, language }`); the command line writes none unless asked (`chkexec run --auto-excel`) |
| **where** | the folder the check item names in its plan file (`outputFolder` of the action: [Where a run is written](#where-a-run-is-written)), else `export/` of the run. **Named `{time}_{NN}_{name}.xlsx`**: the time it is written (as a run is named), the place of the check item in the run, its name; so workbooks of many runs sort in one folder and none replaces another |
| **the window is locked while it is written** | the action stays the one going until its workbook is written (its phase `export`), so no other action starts and the run is not closed meanwhile; the page draws a sheet over the whole window, the head included, saying which check item's workbook is written (`view/RunView.jsx` `ExportLock`), and lets no press and no key through |
| **what was written** | said with the action: the file, how many rows, its folder, *Show the file* (`autoExport` of the action in `run/state`: `{ path, name, dir, rowCount, isCut }`; a line of the log, `export-done`) |
| **when it cannot be written** | the action is done all the same: its result is the truth and is kept. Why is said with the action (`autoExport.error`; the log, `export-failed`), and *Export…* writes the workbook when asked |

It is of the window while it is open: a run opened again shows no line of the workbooks written before, which lie where they were written.

## The window

**One window, small (900 × 680), three faces, no side panel and no tree** (`app/frontend/src/`):

| face | what it shows |
| --- | --- |
| **the setup** (`view/SetupView.jsx`) | three numbered steps on one page and *Start* at the foot, greyed out saying what is still missing. **1 the check plan**: the plan files of the folder as a list, one chosen by a press (*Refresh*, *Another file…*). **2 the database connections**: the connections listed once (*Refresh*, *A file from elsewhere…*, *New connection…*; each with its menu), and under the list the two sides, a connection put under one by its button or by dragging it (several under a side: *A pool of n accounts*; what they lack typed under the row). **3 the output folder**: shown, fixed or not shown, with where a run started now is written, and the tick of the workbooks written as the check items end (on to start with). What the folders hold that is no plan and no connection is said under the lists. A line under the head says the folder worked in ([The config file](#the-config-file)). *Read the plan…* reads the plan whole ([A plan read](#a-plan-read)) |
| **a run** (`view/RunView.jsx`) | **the bar of the actions at the top**: a segment an action, all of one width (never stretched over the bar; more than a line holds wrap), its number at its left and the name of its action after it, in the color of where it stands (not run yet, running, done and clean, done with differences, failed, stopped), the action shown framed. Under it the one action shown (`view/ActionPanel.jsx`): what it checks; while it runs its phase, **its batches as a map of blocks** (`BlockMap` of the kit, as the Migration check draws them: a block a batch in the color of where it stands, waiting, going (with the number of its worker on it), done with every row the same or not, failed, stopped; under the pointer its rows, its worker, its attempts, what it found), its rows; once done its counts, the same map, the columns that differ (each by its display name, its logical name beside it, as wherever a column is named), **its rows that are not the same** a page at a time, narrowed by their outcome (`FilterChipSet`; **beside those chips the number of the rows that are the same**, a chip drawn dashed that is never chosen and says why: they are counted, not listed), **side by side, which is how they start, or as a list** (`PageModeSwitch` beside the pager, side by side first: the row of the source at the left, the rows of the target it found at the right, only the columns something is wrong in, a line between in the color of its outcome: [chk_impl_ui.md](chk_impl_ui.md#side-by-side), drawn the same, `view/sides.js` over the app's `PairedTables`, `@dmt-shared` of its vite config; the choice kept while the window is open); **a row of the list, or a group side by side, opened whole by a click** (`view/RowDialog.jsx`, a large dialog: what the run recorded and how the row judges now, the two rows transposed, every column, a line per pair labelled by how it is compared, how the row is found thick and amber, a pair that differs red; of an ambiguous row the row of the target shown chosen among those it found: [A row whole](chk_impl_ui.md#a-row-whole); `run/row`, of a folder examined `examine/row`). At the foot **the one thing to do next**: *Run action n* (or *Stop* while one goes), and before it, always, *Show the folder* and *Export…* (greyed out while an action runs, saying why: [Exported for people](#exported-for-people)). A click on a segment shows that action again: what is done stays to be looked at |
| **an output folder examined** | the page of a run, read only, with one line saying whether its results came from its plan |

**The demonstration** ([chk_impl_exec_tool_demo.md](chk_impl_exec_tool_demo.md)): offered quietly, an entry of the menu of the head in the setup (⋯, under *Examine an output folder…*: *Try the demonstration*), it sets up an example plan and two databases simulated inside the tool, a person choosing only the output folder; a line under the head says, on every face, that what is shown is the demonstration.

- **Drawn with the Material UI kit of react-comp-misc** (`@wwf971/react-comp-misc/mui`: its theme, `ActionButton` with `disabledWhy`, `DataTable`, `FormDialog`, `DetailDialog`, `FilterChipSet`, `PagerBar`, `NumberField`, `SelectField`), given its words and its store by `src/kit-host.js`, so it looks as the other tools of db-migration-tool do (`@react-doc-apps/AGENTS.md`, *The general components*).
- **The page keeps nothing**: its store (`src/store.js`) is what the core answered last; while an action goes it asks `run/state` every 400 ms. **The language is the system's when the tool has it, and Japanese otherwise** (`src/i18n.js` `systemLanguageOf`: English only when the system says English; any other language, and none said, is Japanese), switched in the head (Japanese in `src/i18n-ja.js`, keyed by the English text; what the core says in English of a column rule is said in Japanese by its form, `JA_PATTERN_LIST`). **Every component of the page that draws a word is an observer** (`observer` of mobx-react-lite): `t()` reads the language shown, and a plain function component under one that observes would keep its words in the language it was first drawn in; a label handed to a component of the kit that does not translate it (the compact `SelectField`) is handed translated.
- **Its words**: an action is a *Count comparison* (件数比較, `row-count`) or a *Data comparison* (データ比較, `row-compare`); the outcomes of a row are the Migration check's (一致, 不一致, 欠落, 複数該当, 判定不可).
- **One line at the top, never two**: the window has no title bar of the system, and the head of the page is its title bar (`App.jsx` `Head`). It drags the window (`data-tauri-drag-region="deep"`: anywhere on it but its buttons; a double click maximizes and restores), and leaves the room of the buttons of the window: on Windows the page draws them at its right end (`WindowButtons` of the kit: minimize, maximize or restore, close, as Windows draws them; close goes through the same question as the system's would), on macOS the system keeps its own over its left end (`titleBarStyle: Overlay`). The window is made in `main.rs` (`window_make`), not in `tauri.conf.json`, as the two systems are told different things: on Windows no frame (`decorations: false`; it is still resized by its edges and keeps its shadow, and maximized it fills the work area exactly), on macOS the title hidden and the buttons placed in the middle of the head.
- The window itself (`app/src-tauri/src/main.rs`) is one command, `api_call(name, param)`, run apart from the window so an api asking a database never holds the page; the system's dialogs choose a file or a folder, a folder is shown in the file manager. Closing the window while an action goes asks first.
- **The content policy of the window lets the page's own styles through** (`tauri.conf.json` `security`: `style-src 'self' 'unsafe-inline'` with `dangerousDisableAssetCspModification: ["style-src"]`). Material UI writes its styles into the page as it draws; Tauri adds a nonce to every source list of the policy, and a browser that sees a nonce ignores `'unsafe-inline'`, so without the second key every style is refused and the page comes up bare (found on the Windows build, which is why that build is looked at: [Tests](#tests)). Scripts keep the nonce: nothing but the page's own script runs.
- **In a browser** (the page developed, or looked at by a test): `chkexec serve` answers the same apis over http (`?backend=http://127.0.0.1:45410`), and a path is typed where the system would be asked; `chkexec serve --config PATH` starts it as the window beside that config file would start.

### A plan read

**A plan is read here as the Migration check tool shows one, and nothing of it is changed** (*Read the plan…* of the first page, of a run and of a folder examined; *What it checks…* of a check item, which shows that item alone; `view/PlanDialog.jsx`, a large dialog of three modes):

| mode | what it shows |
| --- | --- |
| **Document** | the plan as a document, the app's own (`CheckPlanDocument` on the kit's `DocumentSheet`: [chk_impl_ui.md](chk_impl_ui.md#a-plan-read-as-a-document)): its parameters, which table is checked against which, each check item with how its rows are found and how each column is compared, its option set mappings |
| **Scenes** | the plan on the card diagram framework, the app's own scenes (`graph/check-plan-scenes.js` through the diagram host, `DiagramScenes`: [the scenes of a plan](chk_impl_ui.md#the-scenes-of-a-plan)): its board, then by a click the scene of a check item, of a column compared through steps or by an expression, of how rows are found, of a mapping. **No scene is edited**: the provider is given no way to act, the bar offers no pencil |
| **What runs** | what the tool compiled of it: the check items that run, those left out with why, what the plan was told (the tables this dialog had before) |

- **The components are the app's, used where they are, never copied**: the tool's page builds them through its vite config (plugin `chk-dmt-component-host`, aliases `@dmt-app`, `@react-doc`, `@react-comp-misc`; it answers the two modules the diagram host imports with its own, `i18n.js` and `window-chrome.js`, and **fails the build on any other module of the app outside a short list**: never its `store.js`, `api.js`, `ui-state.js`). They are a chunk of their own, loaded when the dialog first opens (`plan-read/PlanRead.jsx`, about 3.4 MB): the first page is as light as before. Their words are the app's dictionaries, joined under the tool's own when the chunk loads (`i18n.js` `dictionaryJoin`).
- **The data is what `check/plan/get` answers in the app**, made by the core for the plan shown (`plan/view`, `core/src/plan_view.rs`): of a migration check plan of the app, its document described by the resolver of the Rust version of the app over a workspace holding nothing; of a plan of the input format, the document the import of the app would make of it (`rust-check-input` `check_import.rs` `plan_document_of`: nothing written); of a run and of a folder examined, of the plan kept in the folder. **Only the plan itself is answered**: over a workspace holding nothing everything it names is *not found*, so what is said of how it stands (problems, what it depends on, what cannot run) is left out; what the tool leaves out is said under *What runs*.
- **Building the page now needs react-doc's checkout** (`CHK_REACT_DOC`, else `{workspace}/2026/react-doc`: `script-build/locate.js`) and the app's renderer source of this repository, beside react-comp-misc.

## The apis

**Every capability is an api of the core** (`api.rs` `Api::call(name, param)`), answering `{ code, message, data }` ([Answers](dmt_impl_api.md#answers)); the window and the command line are clients and add no logic.

| | |
| --- | --- |
| the tool | `app/info`, `format/list` (the lists of the input format as this tool reads it), `placeholder/list` (the placeholders of a folder of results: `{ plan, action, number }`) |
| the config file, the folders | `config/state`: the file found at launch, `{ file, dir, from: option \| environment \| beside \| chosen, state: sound \| wrong, description, connectionFolder, planFolder, outputFolder: { said, path }, outputFolderField, excelSameCell, problemList }`; null: none. `config/open { path }`: another one followed from now on. `library/scan`: the folders read again. `folder/create { dir, description?, connectionFolder, planFolder, outputFolder, outputFolderField?, excelSameCell? }`: a folder for the tool prepared ([A folder prepared](#a-folder-prepared)) |
| the setup | `setup/get`: the plan read and chosen, the connections of each side, and what there is to choose from: `library: { planList, connectionList, otherList }`, `config`, `output: { field, dir, base }`, `environmentProblem: { source, target }`, `excelSameCell`. `output/check { path?, actionId? }`: where a run started now would be written: `{ actionId, root, rootState, planDir, runFolderExample, lastRun }` (`actionId`: of that check item alone, `planDir` then its folder and `lastRun` the last run of it there: [One check item alone](#one-check-item-alone)) |
| the plan | `plan/open { path, id?, kind?, version? }` (a file of the list, or any other), `plan/choose { kind, id, version? }`, `plan/close`; `plan/view { from?: setup \| run \| examine }`: the plan as the app's views read one, `{ from, source: check-plan \| check-input, plan, actionList: [{ id, runId, order }], noteList }` ([A plan read](#a-plan-read)) |
| connections | `connection/add { side, path \| carried }` (a file under one side at a time), `connection/remove { id }`, `connection/option/set { id, workerPerConnection?, rowsPerRequest? }` (auto \| a number), `connection/secret/set { id, secret }`, `connection/test { id }` (a version of the Web API its database answers instead: `apiVersionFound`), `connection/signin/start { id }`, `connection/signin/poll { id, deviceCode }`; one made: `connection/draft/test { connection, secret?, path? }` (`{ who }`, or `{ who: null, error, apiVersionFound }`), `connection/draft/environment/list { connection, secret? }`, `connection/draft/signin/start { connection }`, `connection/draft/signin/poll { deviceCode }`, `connection/create { connection, secret?, isSecretKept?, fileName? \| path? }` ([A connection made here](#a-connection-made-here)); **the connection files**: `connection/list/add { path }` (one from elsewhere listed), `connection/file/get { path }`, `connection/file/update { path, connection?, fileName?, secret?, isSecretKept? }`, `connection/file/copy { path, name?, fileName? }`, `connection/file/delete { path, isForgotten? }` ([The connection files](#the-connection-files)); `library/scan` answers `goneList` |
| a run | `run/start { outDir?, runDir?, workerCount?, autoExcel?, language?, actionId? }` (`actionId`: that check item alone, into a folder of its own: [One check item alone](#one-check-item-alone); `run/state` then says `only`; `autoExcel`: the workbook of each check item written as it ends, on unless said or the config file says otherwise, in `language`: [Written as a check item ends](#written-as-a-check-item-ends); `outDir`: the output folder, when the config file lets one be chosen; `runDir`: exactly that folder, made or gone on with: with a config file only a run found under its output folder; `workerCount`: fewer workers than the connections carry, the command line's `--workers`), `run/state`, `run/action/start { order? }`, `run/action/stop`, `run/rows { order, outcomeList?, offset?, limit?, isSideBySide? }` (`isSideBySide`: the page of rows side by side too, `sideBySide`: `rust-common/check` `sides.rs`, of the action as its result says it), **`run/row { order, row }`** (one row whole: its line, and the row of the source and the rows of the target read again now through the connections of the run (the first account of each side), the two tables held against the databases first as an action run holds them, every column each has there and a row answers, each pair judged again: `rust-common/check` `row.rs`, the Migration check's `check/exec/row`, [A row whole](chk_impl_ui.md#a-row-whole); a database not reached said, `readWhy`), `run/close` |
| a folder examined | `examine/open { path }`, `examine/rows { order, … }`, `examine/row { order, row }` (one row whole as its line holds it: a folder reaches no database; the columns as the plan kept in the folder describes them), `examine/close` |
| the export | `export { from: run \| examine, format: xlsx \| json, mode?: combined \| separate, orderList?, language?, sameCell?: value \| equal, path? }` → `{ format, mode, dir, isDefaultPlace, rowCount, isCut, fileList: [{ path, name, order?, rowCount, isCut, size }] }` ([Exported for people](#exported-for-people)) |
| a pack | `pack/check { path }`: a pack held against its lock, nothing else read of it (its `integrity`, [The plan file](#the-plan-file)) |
| the demonstration | `demo/start`, `demo/leave`, `demo/state`, `demo/clean`, `demo/folder-sample { path }` (the sample of a folder for the tool: [A folder prepared](#a-folder-prepared)) (feature `demo`: [chk_impl_exec_tool_demo.md](chk_impl_exec_tool_demo.md#apart-from-everything-else)) |

## The command line

`chkexec` (`core/src/bin/chkexec.rs`): for the tests and for whoever develops the tool; it is not delivered.

```sh
chkexec call <api> [json]                       # one api, its answer printed
chkexec run --plan plan.yaml --source legacy.yaml --target cloud.yaml --out DIR \
            [--version N] [--plan-id ID] [--workers N] [--secret-source password=…] [--secret-target clientSecret=…] \
            [--export result.xlsx] [--auto-excel] [--language ja]
                                                # a plan run whole into DIR, action after action; run again, it goes on
                                                # (--auto-excel: the workbook of each action as it ends)
chkexec examine DIR                             # an output folder held against its plan
chkexec export DIR [--out FILE | --out-dir DIR --separate] [--format xlsx|json] [--language ja] [--same-cell value|equal]
                                                # no place said: into DIR/export/, under the time
chkexec pack-check FILE                         # a pack held against its lock, its integrity as JSON (ends 1: locked and changed since)
chkexec folder-new DIR [--connection NAME] [--plan NAME] [--output NAME]
                                                # a folder for the tool prepared in DIR: its folders, its config.yaml
chkexec folder-sample DIR                       # the same with examples in it (a plan file, two connection files)
chkexec serve [--port 45410] [--config PATH]    # the apis over http, for the page in a browser (feature dev-server); a config
                                                # file as the window finds one: PATH (the file, or its folder), else CHK_CONFIG,
                                                # else config.yaml beside chkexec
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
    script-build/        locate.js (where react-comp-misc is), run-build.js (mac, win, folder-sample)
    build/               what a build leaves: mac/MigrationCheckExec.app, win/MigrationCheckExec.exe,
                         folder-sample/ (the sample of a folder for the tool) (out of git)
  tests/                 the tests against the Migration check and the mock Web API (python)
```

| | |
| --- | --- |
| needs | Rust (rustup, the stable toolchain), node, react-comp-misc's checkout (`CHK_REACT_COMP_MISC`, else `{workspace}/2025/react-comp-misc`) and, since a plan is read with the app's views, react-doc's (`CHK_REACT_DOC`, else `{workspace}/2026/react-doc`: [A plan read](#a-plan-read)); no python |
| develop | `launch-dev chk-exec`: the window over the page of vite (`cd rust-check-exec/app && npm install && npm run dev`, 45411). `launch-dev chk-exec-app`: in a browser, the core answering over http (`cargo run -p chkexec --features dev-server --bin chkexec -- serve`, 45410) and the page (`npm run dev:frontend`, `http://localhost:45411/?backend=http://127.0.0.1:45410`) |
| `node script-build/run-build.js mac` | `tauri build`: `build/mac/MigrationCheckExec.app` |
| `node script-build/run-build.js folder-sample` | **the sample of a folder for the tool** ([A folder prepared](#a-folder-prepared)): `chkexec folder-sample` run on this machine (`cargo run`), placed into `build/folder-sample/`, a file of the same bytes keeping its time; `win` writes it too, after the exe |
| `node script-build/run-build.js win` | **the Windows executable built on macOS**: `tauri build --runner cargo-xwin --target x86_64-pc-windows-msvc --no-bundle`, then `build/win/MigrationCheckExec.exe`, **one file**. Needs the Rust target `x86_64-pc-windows-msvc`, `cargo-xwin` (which fetches the Windows SDK and CRT it links against) and LLVM (`clang-cl`, `llvm-rc`: `brew install llvm`; `lld-link`: `brew install lld`). The script finds `~/.cargo/bin` and the two of Homebrew itself: none has to be on the PATH of the shell |
| its icon | `app/icon/migration-check-exec/{YYYYMMDD}/` ([The icons](dmt_impl_build.md#the-icons)): the two databases of the migration check, and over them the mark of something run |
| on the machine | **the one file, and the WebView2 runtime of Windows** (part of Windows 11, and of Windows 10 kept up to date; else its installer from Microsoft). Nothing else: the C runtime it needs is the one of Windows 10 and later (no Visual C++ redistributable), the loader of WebView2 is inside the file. It keeps no data folder: nothing stands beside it |

Delivered to the test machine by `copy_to_dest-check-exec.py` (beside the repository, as every script naming that machine: [Delivering a build](dmt_impl_build.md#delivering-a-build-to-a-test-machine)), into `{destination}/rust/`, the folder of every tool of Rust, beside the Rust version of the app (whose delivery leaves its file there); and **a second time, into the sample of a folder for it, `{destination}/check-exec-folder-sample/`** (`MigrationCheckExec.exe`, `config.yaml`, its three folders): started from there it lists the example plan and connections, while `rust/` gets no `config.yaml` (the tool there starts with no folder, every file chosen by hand; the script warns if one is there). The sample's files are sent as the exe is, when newer here; what is written there on the machine (runs, files added by hand) stays; `launch-dev chk-exec-win` builds and sends it alone, and `launch-dev dmt-win` with the rest of db-migration-tool (its build targets, then this tool); the tools named after it, only those: `launch-dev dmt-win check-exec` this tool alone, `launch-dev dmt-win migration-check check-exec` the two. The tool open on that machine holds its file: it is closed before a build is sent.

## Tests

| | holds |
| --- | --- |
| `cargo test -p chkexec demo` | **the whole of the tool run by its apis against the simulated databases of the demonstration**, needing nothing beside the crate: every action finds what the databases were made to hold, a page failed once makes its batch tried again ([Its test](chk_impl_exec_tool_demo.md#its-test)); a row of each outcome of each action read whole again (`run/row`: every column, judged as when it was checked), and of the folder examined (`examine/row`: the line, and why) |
| `cargo test -p chkexec config`, `library`, `connection_new`, `api` | **the config file**: one read (every key, relative and whole paths), every key wrong at once and each said, a folder not there, a format later and the earlier one, an output folder that must be said; the name of a run's folder (its zone, sortable, two in a hundredth of a second), the folder of a plan. **The folders**: every file told by what it holds, one misplaced, one unreadable; where two urls are one environment. **A connection made**: what is typed checked, its file with and without its secret, a file name of a person's own. **The connection files** (`connection_files_are_changed_from_the_list`): one read to be changed (never its secret), renamed with another version of the Web API (the connection under a side follows it), copied, removed; a file under one side at a time; one removed by hand taken out when the folders are read again. **The version of the Web API** (`demo::tests`): a connection saying one the simulated database does not answer is told the one it answers. **The apis together**: a folder prepared is worked in (plans and connections listed, a plan chosen, connections ticked, a pool of two environments said, the output folder fixed), and with no config file every file is chosen by hand. And the sample (`demo::tests`): the tool works in it, the demonstration's runs go where its config file says, each *Start* a new folder; **the workbook of each check item written as it ends** (into `export/` of the run under the time and its place; into the folder a check item names in the plan file, the hash of the plan unchanged; placeholders of the plan's folder and of the check items' filled in, one that is none said before anything starts; none when switched off). `cargo test -p chkexec a_path_takes`: a path with its placeholders, every way a number of digits is written, what is refused |
| `cargo test -p chkexec` | what is pure: values as texts, values compared, the operators, row filters, logic expressions, the format (a resource in its form, what is refused), a plan file and a pack (of `dmt.pack/1` and of the format before, a later one refused), a locked pack checked (intact; a file changed, added, taken out; `lock.yaml` gone; the lock line taken out of `pack.yaml`; the hash in `lock.yaml` edited), the plan as run and its hash, a plan compiled (what is left out, what is an error), a set of rows cut, an expression as sets of rows, the files of the output folder (a batch file that ended and one cut off, rows merged and listed, a folder held by one run at a time) |
| `tests/reference_test.py` | **the tool held against the Migration check itself**: an example (36 tables, about 7000 rows, migrated then changed on both sides) served as two mock Web APIs; a plan of the input format made of its migration check plan, with actions for everything else an action may say (rows found by an expression, lookups by their records, option sets by label, conditions of both sides, a set of rows, the operators, a row count with conditions); run by the Migration check and by `chkexec`; **every row of every action the same outcome, the same target row, the same differences, the same reason**. Then: an earlier version is another hash and its folder refuses the latest; databases that fail (batches failing, tried again, a run that gives up gone on with); a run killed three times and gone on with, a second run asked for its folder meanwhile refused; a folder examined, rows changed by hand and a result of another plan both told |
| `tests/plan_resource_test.py` | **a plan exported from the app as a YAML file, read by the tool, held against the plan file the app writes for the tool**: the reference plan (the same hash of the plan and of each of its 37 actions, the same two left out), both run against the mock databases (the same plan as run, the same rows); the example plan alone (its actions taking their rules from a migration plan left out, naming it) and after *Localize…* (all of them, the same hash) |
| `cargo test -p dmt-check-tool plan_input` | the conversion alone: tables inline, rows found by a key, by an id, by an expression; every way of comparing; a count; what is left out |
| `cargo test -p chkexec plan_view` | the plan as the app's views read one: of a plan of the app, of a plan of the input format in two versions, of the plan kept in the folder of a run (its source file gone: the plan as run) |
| `tests/run_folder_test.py` | **a folder the app prepared, worked in by the tool and held against the Migration check**: its config file the very text the tool writes, its plan and its connections listed, chosen and run, every row the same ([chk_impl_run_folder.md](chk_impl_run_folder.md#tests)); then **check items run alone** (the first, one in the middle, the last, and one of a plan file naming a folder for each): each into its own folder, left before it ran and gone on with, its workbook beside its run, the folder examined sound, what it found the same as among them all; it needs the command line built with `--features dev-server` |
| `tests/ntlm_test.py` | the ntlm sign-in against a server that checks it as MS-NLMP says (the proof computed from the password it knows), signs in a connection and not a request: the run ends as without the sign-in, a connection signed in is used again, a wrong password and none are refused in words before anything is written |
| `tests/format_test.py` | the lists of the input format as this tool reads them against `input_format.py`; the placeholders of a folder of results against those the app lets a person write; **a locked pack checked the same by both**: packs written by the Migration check's container (`pack_container.py`), unlocked, locked, then changed each way, checked by `pack_integrity` and by `chkexec pack-check`: the same answer, the hash of the pack and every problem in the same words |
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
