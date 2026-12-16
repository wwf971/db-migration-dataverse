<!-- The demonstration of the Migration check execution tool: an example check plan run against two databases simulated inside the tool, a person choosing only an output folder. How it stays apart from the rest (a client of the apis, a feature of its own), the simulated databases and the slips placed in them, the example plan, the simulated Web API, the window (where it is offered, the line saying it is shown), a config folder whose databases are the demonstration's (the sample of the config folder), what keeps a demonstration from being taken for a real run, its test. Parent document: chk_impl_exec_tool.md -->

# The Demonstration: Design

**The demonstration lets a person see what the [Migration check execution tool](chk_impl_exec_tool.md) does without a plan file or a database at hand: they choose *Try the demonstration* in the menu of the head (⋯), choose an output folder, and run an example plan action by action.** The plan is real (a pack of Migration check input, the same format as any), the run is real (the same engine, the same driver, an output folder of the same format, examined and exported as any); only the two databases are simulated, inside the tool.

```text
the window                           the core
  Try the demonstration  ──────▶   demo/start
                                     the simulated Web API started (127.0.0.1, a port the system gives)
                                     the example pack written into a temporary folder
                                     the setup replaced, through the apis by their names:
                                       plan/open · connection/remove · connection/add { carried } · connection/test
  an output folder, Start  ─────▶  run/start, run/action/start …    the engine, as for any plan
                                       │  driver: GET http://127.0.0.1:{port}/legacy/api/data/v9.2/…
                                       ▼
                                     the simulated Web API: two databases made from one seed
```

## Apart from everything else

**Nothing of the core knows the demonstration is there.** It is a module of its own (`core/src/demo/`) and a feature of its own (`demo`, on by default): a build without it has none of it. It makes what a person would bring (a plan file, a connection of each side) and a place those connections reach, then sets the setup up through the public apis by their names (`Api::call`), as the window would. From there:

- **the engine and the driver are those of any run**: the driver reaches the simulated databases by their urls as it reaches a real one, and is told nothing;
- **the api has one line for it**: a name beginning with `demo/` is handed to `demo::call` (`api.rs`);
- **the page has two parts for it, apart**: `src/demo.js` (what it asks of the core, whether what is shown is the demonstration) and `src/view/Demo.jsx` (the line saying it is shown), and the entries it gives the menu of the head (`demoMenuItemList`); each placed by one line of `App.jsx`.

| api | does |
| --- | --- |
| `demo/start` | the Web API started (once a process), the pack written (again, with its port), the setup replaced by it: the connections set before removed, the plan opened, the two connections of the pack added and asked who they are. Refused while a run is open. Answers `{ setup, demo }` |
| `demo/leave` | the connections of the simulated databases removed, the plan closed when it is the demonstration's. Answers `{ setup, demo }` |
| `demo/state` | `{ planId, planPath, url }`: the id of the example plan, where its pack is, where the Web API answers (null before the start) |
| `demo/config-sample { path }` | a config folder whose databases are the demonstration's written into a folder holding no `config.yaml` ([A config folder of the demonstration](#a-config-folder-of-the-demonstration)); the command line's `chkexec config-sample DIR`. Answers `{ path, fileList }` |

## The databases

`demo/data.rs`: two databases made from one seed, the same on every machine and every time, and in the cloud the slips a migration leaves, placed on purpose on rows of their own and counted (`Expect`), so what each action should find is known before it runs.

| legacy (移行元) | rows | cloud (移行先) | rows | what the cloud holds otherwise |
| --- | --- | --- | --- | --- |
| `account` 取引先 | 600 | `account` | 597 | 3 missing, 4 names written otherwise (`株式会社` → `（株）`), 2 sales off by 1000; telephones of full width in the legacy side (half the rows), half width in the cloud; the rank an option set of other values with the same labels; the time made set again on migration |
| `contact` 取引先担当者 | 1500 | `contact` | 1498 | 2 missing, 5 mail addresses changed, 3 companies (a lookup) changed; capitals in some legacy addresses; one legacy telephone with an extension typed after it, longer than the cloud's column takes |
| `new_lease` 賃貸契約 | 400 | `new_contract` 契約 | 400 | its own ids (a row found by the contract number): 2 missing, 2 numbers held twice, 3 rents with the consumption tax added |

## The example plan

`demo/pack.rs`: a pack of Migration check input (`dmt.check-input-pack/1`) holding one versioned plan, `デモ用の移行検証計画` (id `demo-check-plan`, one version, kept), and the connections of the two databases (`resource/connection/demo-legacy.yaml`, `demo-cloud.yaml`: no secret, auth `none`, `retryMax: 1`). Options: batches of 200, pages of 200, 4 at once, a batch tried 3 times.

| | action | kind | what it shows | what it finds |
| --- | --- | --- | --- | --- |
| 1 | 取引先の件数 | 件数比較 | a row count | 600 and 597 |
| 2 | 取引先 | データ比較 | by id; a step (`half-width`), an option set by its label, a column not compared and why | 591 same, 6 different, 3 missing |
| 3 | 取引先担当者 | データ比較 | by id; steps on both sides (`lower`), a step that refuses a value (`check-length`), a lookup by id; **a batch failed and tried again** | 1489 same, 8 different, 2 missing, 1 not judged |
| 4 | 賃貸契約 → 契約 | データ比較 | by a key (the contract number) between two tables of other names; side by side, a row of each outcome: the rents of the rows that differ, the two rows each ambiguous row finds (each would be the same: two rows of one number), the place of a missing row | 393 same, 3 different, 2 missing, 2 ambiguous |
| 5 | 取引先担当者の件数 | 件数比較 | a row count | 1500 and 1498 |

**The plan is the same every time** (its ids, its times, its words), so its hash is too: a demonstration stopped, or its window closed, is gone on with from its folder as any run is. Only the connections change, with the port the Web API was given; they are not part of the plan.

The pack is written into `{temporary folder}/migration-check-exec-demo-{port}/demo-check-plan.zip`, a folder a port, so two windows each have their own; it is a file of the format and can be opened in Migration check input to read the example.

### Its temporary files

**That folder is the one thing the tool puts in the temporary folder of the system, and it goes**:

- **when the demonstration is left** (*Leave the demonstration*, `demo/leave`): a run made of it holds the pack in its own folder, so nothing needs it any more; tried again, it is written again;
- **when the window closes** (`Api::exit`, called by the window as it ends: this window's folder alone);
- **on demand**: *Remove the temporary files of the demonstration (n)* in the menu of the head (`demo/clean`): every folder of the demonstration there, those other windows left too (one that ended without removing its own: killed, the machine stopped), but the one of a demonstration open now in this window. Greyed out, saying why, when there is none to remove.

Only folders named `migration-check-exec-demo-*` are ever removed; nothing else of the temporary folder.

## The simulated Web API

`demo/server.rs`: the two databases answered as the Dataverse Web API at `http://127.0.0.1:{port}/legacy` and `/cloud`, **on this machine alone** (listening on 127.0.0.1: no rule of a firewall is asked for), **a thread a connection**, its requests answered one after the other while the client keeps it (HTTP/1.1 written in the module, no library: every worker holds its connection for a whole action, and a server whose threads are shared by connections made one of eight workers connecting at once wait 30 s for its first answer). It answers what the driver asks and nothing more: `WhoAmI`, `RetrieveVersion`, `EntityDefinitions(LogicalName='…')` and its `Attributes`, rows in the order of the ids (SQL Server's) after, from and before an id, rows by their ids, a lookup with the name of the row it refers to as its formatted value. A filter it does not read is refused (400).

What a real one does besides, it does too, so that a person sees it:

- **every answer takes its time** (a page 250 ms, rows by their ids 120 ms, metadata 20 ms), so an action is seen going;
- **the cloud recommends a parallelism on every answer, the legacy side none** (`x-ms-dop-hint: 8`, as Dataverse online does; a server on premises says nothing): left to auto, the cloud's connection carries 8 batches at once, the legacy one 4, and the run 4, held by the source ([Workers](chk_impl_exec_tool.md#workers));
- **one page of the legacy contacts fails the first time it is asked** (503, every other time): the connection asks a request once (`retryMax: 1`), so the batch fails, is tried again and ends, and the result says *1 of 9 attempts failed and was tried again*.

**A database on this machine is never asked through a proxy of the system** (`driver/webapi.rs`, for every connection, not for the demonstration alone): Windows itself never sends a loopback address to one, while the http client would, and a machine behind a proxy would then not reach the simulated databases.

## The window

- **Offered quietly, an entry of the menu of the head** (⋯, in the setup): *Try the demonstration*; while it is shown, *Leave the demonstration*. Not a box on the page: on a production machine the tool is used for real plans, and the demonstration stays out of the way. Connections set before give way to it, asked first.
- **A line under the head says that what is shown is the demonstration**, on each face, whenever the plan shown is the example plan (by its id): in the setup (with *Leave the demonstration*), in a run (*the two databases are simulated inside this tool; what is found here is of no real database*), and in an output folder examined, even in another session (*this output folder holds a run of the demonstration*).
- What it sets up is shown as any setup is: the plan file (its temporary path), the two connections (`デモ用の移行元（模擬）`, `デモ用の移行先（模擬）`, their urls on 127.0.0.1, who they answered as), the output folder still to choose.

## A config folder of the demonstration

**A config folder may say its databases are the demonstration's** (`connection: demonstration`: [The config folder](chk_impl_exec_tool.md#the-config-folder)), so the mode it puts the tool in is seen anywhere, with no database at hand. It stays a client of the apis:

- **the core opens the plan of the folder at launch, as any** (a pack of the example plan alone, `pack.rs` `plan_pack_bytes`: the same plan, so the same hash, carrying no connection);
- **the page starts the demonstration as ever** (`demo.js` `demoOfConfig`, once, as the setup is first read), and `demo/start`, seeing the setup's `config` say so, **keeps that plan** (refusing one that is not the example plan: the simulated databases hold only what it checks) and adds the two connections by files of their own written beside its pack in its temporary folder (`pack::connection_text`), then asks who they are. The core lets the demonstration set up the connections a config folder fixes for that call alone (`api.rs`, `SetupByConfig`, on its thread);
- **the setup stays fixed by the folder**: *Leave the demonstration* is refused, greyed saying why; *Start* writes each run into a new folder of the config folder, named by its time. The line of the demonstration is shown under the line of the config folder.

`demo/config-sample` writes the sample (`sample/` of the module, included in the executable): `config.yaml` (every key commented in English and Japanese), `demo-check-plan.zip`, and `example-real/` (a config file and two connection files of real databases, an on-premises server by ntlm and Dataverse online by client credentials, to be copied up and changed). The build writes it beside the exe it delivers ([Building and delivering](chk_impl_exec_tool.md#building-and-delivering)).

## Never taken for a real run

The tool runs on production machines: a demonstration's results must never be read as those of real databases.

- The plan says so: its name (`デモ用の移行検証計画`), its description (in Japanese and English), its version's alias (`デモ`), its id; so do the names and urls of its connections. All of it is frozen into the output folder (`check-exec.yaml`, `plan/`) and into every export.
- The page says so on every face, from the plan's id alone, so a folder examined later says it too.
- It reaches no real database: its connections name 127.0.0.1, and nothing of it can be pointed elsewhere but by replacing them by hand, which ends the demonstration's line as soon as the plan is another.

## Its test

`cargo test -p chkexec demo`: the world made the same twice, the pack of the plan alone holding the same plan (the same hash, the same bytes every time), the Web API answering as the driver asks, the page that fails once, the pack read as a pack of the format and compiled with no problem, its hash independent of the port; and **the whole of the tool run by its apis against the simulated databases** (`demo::tests::the_demonstration_finds_what_was_put_in_it`): every action finds what the databases were made to hold (`Expect`), the failed page makes its batch tried again, *Leave* leaves the setup empty; and a config folder of the demonstration (`demo::tests::a_config_folder_of_the_demonstration_runs_each_start_into_a_folder_of_its_time`): written by `demo/config-sample` (never over a folder holding a config), its plan opened at launch, every change refused saying the folder, the demonstration adding the connections, two *Start*s two folders of their time. The tests of the demonstration run one at a time (they share its Web API and its temporary folder). In the tests the answers take no time. It is the one test of the engine needing nothing beside the crate.
