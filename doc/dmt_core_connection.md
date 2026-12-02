<!-- Connections, connection pools, API systems: how a database is reached and as whom. Parent document: dmt_core.md. Methods, authentication, drivers in detail: dmt_impl_connection.md -->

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
| secret | none: `secret/{connection}.yaml` | the password, client secret, token, refresh token of a connection (mode 600, never in git, never in an answer) |

- **A database speaks one API system for good**, chosen when it is made; its connections are of that method. A rehearsal and the production run are the same database reached otherwise.
- **A connection is one account.** Several ways of signing in (`ntlm`, `entra-user` by a sign-in page or a password, `oauth-client-credentials`, `basic`, `bearer`, `none`), each asking only what it needs.
- **A pool is the accounts an execution works through**: every connection of it a worker (`workerPerConnection` each), so thirty accounts carry thirty times what one account may ask of the database. A pool is **bound to an execution run by run**, never part of a plan ([dmt_core_mig_exec.md](dmt_core_mig_exec.md#accounts-bound-run-by-run)).
- Actions sent to them: `connection.test` (WhoAmI and the version), `pool.test` (every account side by side; two answering as one user share the limits of one).

Methods, authentication, signing in, options, drivers, the local database and the mock Web API: [dmt_impl_connection.md](dmt_impl_connection.md).
