<!-- Connections, connection pools, API systems: how a database is reached and as whom; requests at once, and why several accounts (the limits of each). Parent document: dmt_core.md. Methods, authentication, drivers in detail: dmt_impl_connection.md -->

# Connection, Pool

How a database is reached, and as whom. Three resources:

```text
/api/webapi           an API system: how the tool speaks to a database. Built in, never made or named
/connection/{id}      one way in, as one account: method, url, authentication, options
/pool/{id}            several connections of one database, worked through side by side

database ── speaks (for good) ──▶ API system
database ── reached through ────▶ connection (the first: by default)
pool ────── connections to ─────▶ database          mig-exec ── bound per run ──▶ pool | connection
```

| resource | item | holds |
| --- | --- | --- |
| connection | `connection`, key `{id}` | `{ name, method, url, apiVersion, auth: { kind, … }, option, rank }`; `rank`: its place among the connections, as a person puts them in order (`connection/move`, dragged in the folder *Accounts* of the side panel or in the list of the page *Connections*): the order of every list of them ([The order of a list](dmt_core.md#the-order-of-a-list)) |
| pool | `pool`, key `{id}` | `{ name, description, database, connectionList, workerPerConnection }` |
| secret | none: `secret/{connection}.yaml` | the password, client secret, token, refresh token of a connection (mode 600, never in git, never in an answer; in a file only when a pack is exported with them: [dmt_impl_pack.md](dmt_impl_pack.md#the-secrets-of-a-connection)) |

- **A database speaks one API system for good**, chosen when it is made; its connections are of that method. A rehearsal and the production run are the same database reached otherwise.
- **A connection is one account.** Several ways of signing in (`ntlm`, `entra-user` by a sign-in page or a password, `oauth-client-credentials`, `basic`, `bearer`, `none`), each asking only what it needs.
- **A pool is the accounts an execution works through**: every connection of it a worker (`workerPerConnection` each), so thirty accounts carry thirty times what one account may ask of the database. A pool is **bound to an execution run by run**, never part of a plan ([dmt_core_mig_exec.md](dmt_core_mig_exec.md#accounts-bound-run-by-run)).
- Actions sent to them: `connection.test` (WhoAmI and the version), `pool.test` (every account side by side; two answering as one user share the limits of one).

Methods, authentication, signing in, options, drivers, the local database and the mock Web API: [dmt_impl_connection.md](dmt_impl_connection.md).

<a id="requests-at-once"></a>

## Requests at once

**Why the tools ask a database several things at once, and when they gain nothing by it.** The same holds for every tool that reads or writes rows in batches: the Migration check and its workers ([chk_impl.md](chk_impl.md#workers)), a migration execution ([dmt_impl_execution.md](dmt_impl_execution.md#workers)), the Migration check execution tool ([chk_impl_exec_tool.md](chk_impl_exec_tool.md#workers)).

**A request spends nearly all its time waiting for the server.** Reading a page of rows, the server runs the query and builds the answer (often around a second); the answer itself, a few hundred kilobytes, crosses the network in tens of milliseconds. A worker asks its next request only once the last one is answered, so while it waits, the network and the tool are idle and the server works on one request of ours, though it could work on several side by side. Four workers ask four requests at once:

```text
one worker, four pages

request 1  [==== 1 s ====]
request 2                 [==== 1 s ====]
request 3                                [==== 1 s ====]
request 4                                               [==== 1 s ====]
                                                                  ≈ 4 s

four workers, four pages

request 1  [==== 1 s ====]
request 2  [==== 1 s ====]
request 3  [==== 1 s ====]
request 4  [==== 1 s ====]
                     ≈ 1 s
```

Each request still takes its second; what is gained is not waiting for one answer before asking the next. Not threads: the tools' threads are only a way of having four requests asked at once.

- **It holds while the server has room for them.** A server that is busy already, or one that works on one request at a time, queues them: four workers then take as long as one, and add their load to it. On a production server that people use, fewer is the kinder choice. What a server has room for is measured, not assumed: the same action with one worker, then with four; the same time twice says one is enough.
- **Dataverse online says what it takes well**: every answer carries the degree of parallelism it recommends for the environment (`x-ms-dop-hint`). More than that is slower, not faster, and it is the environment's, shared by every client and account reaching it. A server on premises says nothing.
- **Fewer requests is the other way to the same end.** Rows read as a page of a range of ids cost one round trip; the same rows asked by their ids cost one every 50 ids (a url holds no more). A batch whose rows are found by the same id on both sides reads the target as the range of its ids ([chk_impl_exec_tool.md](chk_impl_exec_tool.md#workers)).

### Several accounts

**Dataverse online limits each account, not each tool** (*service protection API limits*, per user and per web server of the environment): within a sliding window of 5 minutes, 6000 requests and 20 minutes of combined execution time; 52 requests at once (or more). Twenty minutes of server time in five is about **four requests running all the time**: an account asked harder is answered `429` (wait, then ask again; the tools do, and count it as throttled) and gains nothing. A pool, several accounts of one database (`/pool/{id}`), multiplies those limits:

| what holds the work back | a pool of accounts |
| --- | --- |
| **one account's limits**: answers `429` (throttled, in the log of a run), on Dataverse online | **helps**: each account brings its own limits |
| **the server**: its room for requests, the environment's recommended parallelism (`x-ms-dop-hint`), which every account shares | does not help: more accounts add load, not speed |
| a server on premises (no service protection limits unless an administrator set them) | does not help: it adds accounts to keep, nothing else |

So a pool is for Dataverse online when one account is throttled, and the number of workers is for how much the server takes: the two are set apart. In db-migration-tool, a pool is every account of it a worker, each `workerPerConnection` times (1 when not said); in the Migration check execution tool, each connection carries `workerPerConnection` batches at once, auto following `x-ms-dop-hint` ([chk_impl_exec_tool.md](chk_impl_exec_tool.md#workers)).

Microsoft's documents of the limits and of the hint: *Service protection API limits* (learn.microsoft.com/power-apps/developer/data-platform/api-limits), *Send parallel requests* (learn.microsoft.com/power-apps/developer/data-platform/send-parallel-requests).
