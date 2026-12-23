<!-- API systems, databases, connections, secrets, and the drivers reaching a database. Parent document: dmt_impl.md -->

# Databases, Connections, Drivers: Design

```text
/api/webapi              how the tool speaks to it: an API system, built in  ◄─ speaks (for good)
database legacy              a database instance, an item of the workspace     ─┐ reached through
connection legacy-prod       how it is reached and as whom: webapi, a url,  ◄┘
                         ntlm as CORP\\migrator, options
secret/legacy-prod.yaml      the password (mode 600, out of git)
        │ driver_of_database
        ▼
a driver (webapi | local)   who_am_i, schema_read, row_page, row_get_many, row_find, write
```

## API systems

An **API system** is a way the tool speaks to a database. They are **resources the tool brings along** (`dmt/driver/api_system.py`, `/api/{id}` in the graph): nobody makes, renames or removes one.

| id | what | driver |
| --- | --- | --- |
| `webapi` | the Dataverse Web API (OData v4) | yes |
| `local` | [the local database](#the-local-database) | yes |
| `sdk-dotnet` | the SOAP organization service through the .NET SDK (what XrmToolBox speaks) | not yet |
| `tds` | the TDS endpoint of an online database, read-only | not yet |
| `sqlserver` | the SQL Server of an on-premises database, through its filtered views | not yet |

- **A database names one when it is made, and keeps it** (`api`): `database/update` refuses another, since everything read from the database and every plan was made through it; the same data spoken to otherwise is another database (a local database served by the mock Web API is a `webapi` database of its own). A database made without one speaks what its first connection does, else `webapi`.
- **Its connections are of that method**: binding a connection of another method is refused.
- One without a driver is listed all the same (`isAvailable: false`), so what a database could be reached by is seen where it is chosen; registering a driver for it ([Drivers](#drivers)) makes it available. `api/system/list` answers them.

## Databases

A **database** is a database instance ([dmt_core_database.md](dmt_core_database.md)): `{ id, name, description, kind: dataverse, api, connectionList, note }`, an item of the workspace object. It is **neither source nor target**: a migration plan says which it is, by its parameters, and one database may be the source of a plan and the target of another. What was read from it lies under its key in the same object ([dmt_impl_schema.md](dmt_impl_schema.md#the-object-of-a-database)).

- `connectionList` are the connections reaching it. **A database may be reached by several**: Dataverse can be signed in to in more than one way, and by many accounts. The first is the one it is reached through when nothing says otherwise (`connection` names it; a scan, a canvas, a test, an execution with no pool); `database/bind` makes a connection the first, `database/connection/add`, `/remove` change the others. A rehearsal and the production run are the **same database reached otherwise**: a plan names databases, not connections, and an execution meets whatever is bound to it when it runs; its preflight says first whether the tables it meets are still those of the plan it froze (`preflight-table`, [Actions](dmt_core_mig_plan.md#actions)).

**Ids are the tool's.** A database, a connection, a pool, a canvas, a migration plan and execution, a migration check plan and execution, a diagram each get their id when they are made (`id_new`, `dmt/util/ids.py`: digits and lowercase letters, saying nothing of what it names, sorting by creation), never from a person and never from a name. `create` takes an `id` only for a script that must name what it makes (the example: `legacy`, `cloud`). A resource made without a name gets one of its own, its kind and a number (`Connection 3`, `name_default`); the forms of the app show that name in grey in the field and send it when the field is left empty.

## Connections

A **connection** is how a database is reached and as whom, a resource of its own: `{ id, name, method, url, apiVersion, auth: { kind, ... }, option }`.

### Methods

| method | url | what it is |
| --- | --- | --- |
| `webapi` | `https://<org>.crm7.dynamics.com`, `http://<server>:<port>/<org>` | the Dataverse Web API (OData v4, `{url}/api/data/v{apiVersion}/`), which an on-premises database (8.0 and later) and the online one both expose: the one method used on both sides (`@react-doc-apps/0-report-xrmtoolbox.md` §5) |
| `local` | the folder of a local database (relative to the project) | [the local database](#the-local-database), for rehearsals and tests |

### Authentication

Sign-in, environment discovery and Dataverse requests share `dmt/driver/http.py`. The app-wide boolean [`network.trustWindowsCertificates`](dmt_impl_config.md) defaults to false, retaining Requests' normal certificate bundle. Opting in with true makes Windows HTTPS use the Windows trusted certificate stores through Python's default SSL context, including corporate certificate authorities installed by the administrator. Neither value disables hostname or certificate verification. Other platforms retain Requests' default trust. An explicit `REQUESTS_CA_BUNDLE` (or Requests' `CURL_CA_BUNDLE` fallback) takes precedence; proxy selection continues to follow Requests' environment/system settings. Restart the app after changing the setting so all sessions use the new policy. The backend requires `requests>=2.32.3` (`python -m pip install -r backend/requirements.txt`); no certificate files or proxy credentials are embedded in the build.

`auth.kind` of a `webapi` connection:

| kind | for | keys | secret |
| --- | --- | --- | --- |
| `none` | a mock, a proxy authenticating for us | | |
| `bearer` | a token got elsewhere | | `token` |
| `basic` | a mock, a reverse proxy | `user` | `password` |
| `ntlm` | on-premises AD (Legacy); needs the python package `requests_ntlm` | `domain`, `user` | `password` |
| `entra-user` | a person's Microsoft account, the online database: [signed in](#signing-in-with-a-microsoft-account) on Microsoft's page, or its user and password directly | `user`, `tenant` (default: the organization of the account), `clientId`, `authority`, `discovery` | `password` (optional), `refreshToken` (written by the sign-in) |
| `oauth-client-credentials` | an Entra ID app with an application user (Cloud); the token is asked again before it expires and after a 401 | `tenant`, `clientId`, `scope` (default `{url}/.default`), `authority` | `clientSecret` |

**A secret never lies in the file of a connection.** `connection/secret/set` writes it to `secret/{id}.yaml` (mode 600, out of git); or the connection names where to read it, `password: env:LEGACY_PASSWORD`, `clientSecret: file:~/keys/cloud`. An answer never carries a secret, only `secretState { password: stored | env:… | file:… }`. A connection file holding a secret in clear is refused.

<a id="the-proxy-of-the-system"></a>**The proxy of the system, in the Rust driver** (rust-common `driver/src/webapi.rs`: `apply_system_proxy`, used by the client of a database and by the client of the sign-in, `auth.rs`). Python's Requests follows the environment and the settings of Windows by itself. The http client of Rust reads the proxy of the system too, and misses what the system applies beside it, so the driver says it:

| | |
| --- | --- |
| reached directly | a host of this machine (`localhost`, a loopback address); a host `NO_PROXY` / `no_proxy` names (patterns between commas); on Windows, a host `ProxyOverride` names (`HKCU\Software\Microsoft\Windows\CurrentVersion\Internet Settings`, patterns between semicolons): an internal database a proxy of a company answers 503 for |
| a pattern | `*` any host; `<local>` a name without a dot; `*.suffix` and `.suffix` the suffix and what is under it; `prefix*` what starts so; else the host itself; a port after it is passed over; case does not count |
| the proxy named by Windows | while `ProxyEnable` is 1, `ProxyServer`: one address for http and https (`127.0.0.1:8888`), **or one a protocol** (`http=127.0.0.1:8888;https=127.0.0.1:8888`), which the http client does not read by itself: the sign-in of Entra then went out directly and timed out behind the proxy. An address without a scheme is an http proxy |

### Signing in with a Microsoft account

`entra-user` is for a person rather than an app. Two ways, both asking Entra ID for a token as a public client (`clientId`; by default the app Microsoft publishes for developing against Dataverse, `51f81489-…`; an organization that does not allow it registers its own, with the permission Dynamics CRM `user_impersonation`):

| | |
| --- | --- |
| **sign in** (the device code flow) | `connection/signin/start { id }` answers a code and the address of Microsoft's page (`userCode`, `verificationUri`, `deviceCode`, `interval`, `expiresIn`). The person types the code there and signs in with user, password and whatever second factor the account asks: the tool never sees them. `connection/signin/poll { id, deviceCode }` answers `{ status: pending }` until they are through, then stores the refresh token as the secret `refreshToken` and answers `{ status: done, connection }`. Nothing of a sign-in in progress is kept in the backend: the client holds the device code and polls. `dmt connection signin ID` does both from a terminal; the app shows the code in a dialog and opens the page in a small window |
| **user and password** (the password flow) | with `user` and the secret `password` and no refresh token, the token is asked with them directly. Entra refuses this for an account with a second factor, and the error says to sign in instead |

A token is asked again before it expires and after a 401, from the refresh token; Entra gives a new refresh token each time, and the newest is kept (the driver is given a way to write that one secret).

**The environment need not be named.** The `url` of such a connection may be the url of the database (`https://<org>.crm5.dynamics.com`); or what a person has at hand instead (the id of the environment, the id of the organization, the address of the environment in the maker portal, `https://make.powerapps.com/environments/{id}/…`); or nothing. The discovery service of Dataverse (`https://globaldisco.crm.dynamics.com`) lists the environments the account sees, and `connection/environment/list { id }` answers them (`{ id, organizationId, name, uniqueName, url, region, version }`, by name) with the connection, after settling what needs no person: the environment named by an id, or the only one there is, becomes the `url`. With several and none named the `url` stays empty until one is chosen (`connection/update { url }`), and the connection says so when it is used. A sign-in ends the same way (`connection/signin/poll` answers `{ status: done, connection, environmentList }`); with user and password no sign-in is needed, the list is asked at once.

**What a form asks.** `connection/method/list` says, per kind of authentication, only what means something for it: how the place is named (`url: { label, hint, isRequired }`: an *Environment*, optional, for a Microsoft account; a *Url*, mandatory, for the others), the keys (`fieldList`), the secrets (`secretList`), and what is seldom needed (`advancedList`: the tenant, the app id), each `{ id, label, hint?, isRequired? }`. The forms of the app are built from it.

<a id="the-version-of-the-web-api"></a>**The version of the Web API.** A connection asks its database at `{url}/api/data/v{apiVersion}/`, 9.2 when it says none. **A database on premises often answers an earlier one** (9.1, 9.0, 8.2), and a connection saying a later one fails at every request, so the version is asked with the rest in every form of a connection (the app: `ConnectionFields`, no longer behind *More options*; the Migration check execution tool: [chk_impl_exec_tool.md](chk_impl_exec_tool.md#the-connection-files)). **A test that fails says which version the database answers**: when `connection/test` fails for no reason of the sign-in or of the network, the other versions are asked in turn (WhoAmI: 9.2, 9.1, 9.0, 8.2, 8.1, 8.0; `api_version_probe` of `dmt/driver/registry.py`, of rust-common `driver/src/webapi.rs`), and the one that answers is said after the refusal (*… Its database answers version 9.1 of the Web API, not 9.2: set the Api version of the connection to 9.1*).

### Options

`option` of a connection, with their defaults: `timeoutSec 60`, `maxConcurrency 8` (requests in flight at once through this connection, whatever the number of tasks), `pageSize 500`, `retryMax 4` (attempts of a request failing for a reason that passes), `useBatchRequest true` and `requestPerBatch 50` (writes grouped into `$batch` requests, at most 1000), `bypassPlugin false` (`MSCRM.BypassCustomPluginExecution: true` on every write, so the custom plugins of the target do not fire during the load).

## Connection pools

**A pool is several connections reaching one database, each an account of its own, which an execution works through side by side.** A database limits what one account may ask of it (Dataverse: requests per user in a window, requests in flight); thirty accounts are allowed thirty times as much. A pool is the resource saying which accounts those are.

```text
pool/{id}.yaml    { id, name, description, database, connectionList, workerPerConnection }

connection ◀─┐
connection ◀─┼─ pool ──▶ database        mig-exec ──▶ pool   (bound per side, run by run)
connection ◀─┘
```

- A connection stays what it is: one account, one way in. A pool holds connections, it does not replace them; what is in a pool of a database is also among the connections of that database.
- `workerPerConnection` (1 to 16, 1 by default) is how many tasks may be in flight through one account at a time. The pool carries `connections × workerPerConnection` **workers** at once; 1 keeps every account within its own limits.
- **Bound to an execution, per side, run by run** (`mig-exec/bind { binding: { source?: { pool }, target?: { pool } } }`): a side with a pool is worked through its connections, a side without through the first connection of its database. It is not part of the plan and is changed whenever no run goes; every run journals what it ran with, and its preflight asks every account again first (`preflight-account`, [dmt_core_mig_exec.md](dmt_core_mig_exec.md#accounts-bound-run-by-run)).
- `DriverPool` (`dmt/driver/pool.py`) is a driver made of drivers: what works with a driver works with a pool and knows nothing of it. A thread asking it for something is given one of its drivers the first time, in turn, and keeps it; a worker of the engine is a thread, so **each worker works as one account**.
- Accounts are added many at once: `pool/account/add { id, accountList: [{ user, password }], template }` makes a connection for each, like a connection the pool or its database already has (same database, same way of signing in), its password in its own secret file; a user already there is passed over. In the app: a line per account, pasted.
- `pool.test` (a [message](dmt_impl_message.md#actions) sent to the pool) asks WhoAmI through every connection side by side: which answer, and whether two answer as the same user, who would then share the limits of one account.

`pool/list`, `pool/get` (with its connections described), `pool/create { database, name?, connectionList?, workerPerConnection? }`, `pool/update`, `pool/remove` (its connections stay), `pool/account/add`.

## Drivers

The option-set scan, with any parameters but its defaults, uses `choice_all_list`: the default implementation combines the driver's schema choices and global definitions, and takes each set's `usageList` (the table columns using it) from the schema's columns. Web API overrides it to read only option metadata from every table, including Boolean, state, status, picklist and multiselect casts, plus unused global definitions, noting each column on its set as it goes. It retains all returned label languages by LCID; older snapshots without these maps remain readable. No rows or unrelated relationship metadata are queried for this scan. The scan keeps or drops the local sets and the `usageList` as its parameters say ([Scans](dmt_core_database.md#scans)).

A **driver** is a way of reaching a database, behind one interface (`dmt/driver/base.py`): the layers above speak of tables (`{ logical, entitySet, primaryId }`), rows (values by logical name, a lookup by the id it refers to) and writes, never of a url or a query.

```text
who_am_i()                                  { userId, organizationId, version }
table_name_list()                           the names of every table, without columns (one request where the method has one)
choice_global_list()                        the global option sets with their options
choice_all_list(progress?)                  every global/local option set with available localized labels
schema_read(tableFilter)                    the schema in the neutral form (dmt_impl_schema.md#the-object-of-a-database)
count(table)                                exact
row_page(table, columnList, after, size, lo, hi)   rows in the order of the primary id as the database orders it,
                                            after an id, within [lo, hi): a keyset scan
row_get(table, id), row_get_many(table, idList), row_find(table, where)
write([{ op: upsert | create | update, table, id?, values, lookups },
       { op: associate, table, id, navigation, target, targetId }])
  -> [{ ok, id, status, code, error, isTransient, isExisting }]
partition_bound_list(count)                 the bounds dividing every id into count ranges
fetch_page(fetchXml, page, pageSize, cookie)       one page of the rows a FetchXML query answers (FetchXML, below)
```

A driver owns its transport: the requests in flight (`maxConcurrency`), retrying what fails for a reason that passes (429 waits `Retry-After`, 5xx and the network back off), grouping writes. A result that means "it is there already" (a second association, a create of an existing id: `0x80040237`) is a success with `isExisting`, since a write done again after an interruption meets exactly that.

**Ids are ordered as SQL Server orders a uniqueidentifier**: the last group of the text first (`guid_sort_key`). A keyset scan (`id gt {last}` with `$orderby` on the id) is consistent in that order, and so is a partition of the ids by bounds varying only the first two digits of the last group (`00000000-0000-0000-0000-80…`, up to 256 ranges): each range is read side by side, with no row read twice or missed.

A new method is a new driver registered by its name (`driver_register`): SQL Server's filtered views for reading Legacy, the SOAP organization service, the TDS endpoint ([TODO](dmt_impl_TODO.md#drivers)). Nothing above changes.

### FetchXML

<a id="fetchxml"></a>**Beside the reads by table, a driver answers a whole FetchXML query, page by page** (`Driver.fetch_page`; what the drivers share of it: `dmt/driver/fetchxml.py`): what a person asks of a database directly ([the plugin Query](dmt_impl_plugin_query.md)). The layers above hand the query as text and get rows whose keys the query names itself:

```text
fetch_page(fetchXml, page, pageSize, cookie) -> { rowList: [{ value, text }], isMore, cookie }
  key      a column of the first table by its logical name; of a linked table `alias.column`; an aggregate,
           or an attribute given an alias, by that alias
  value    as the database holds it          text    what it shows for a value that is not what it holds:
                                                      the label of an option, the primary name of what a lookup refers to
```

| | |
| --- | --- |
| paging | `count`, `page` and `paging-cookie` are set on `<fetch>` by the driver (`fetch_paged`); a query with `top` answers its rows at once, unchanged. `isMore` says a page follows; `cookie` is what the page answered, given back as it is with the next |
| `webapi` | `GET {set}?fetchXml=…` with `Prefer: odata.include-annotations="*"`: the set of the first table asked of the metadata once per table (`EntityDefinitions(LogicalName=…)`), a lookup of the first table read from `_{column}_value`, `text` from the formatted values, `isMore` from `@Microsoft.Dynamics.CRM.morerecords`, the cookie from `@Microsoft.Dynamics.CRM.fetchxmlpagingcookie` (decoded twice, as Dataverse encodes it) |
| `local` | answered by the local database itself (`dmt/local/fetchxml.py`, below) |
| a pool | by one of its accounts |

A method that reads no FetchXML refuses it in words. What the database refuses (a column the table lacks, an operator) is a `DriverError` with what it said.

### webapi

| | |
| --- | --- |
| metadata | `EntityDefinitions` alone for the names of the tables; `GlobalOptionSetDefinitions` for the global option sets (a two-option set has `TrueOption` and `FalseOption`); for a schema, `EntityDefinitions` (`$filter` by the tables wanted, up to 20 names: more are read whole and kept by name, a url having a length), each one's `Attributes` (and the casts `String`, `Memo`, `Lookup`, `Picklist`, `State`, `Status`, `MultiSelectPicklist` for what only they have: length, targets, option sets), `ManyToOneRelationships` (the navigation property of each lookup), `ManyToManyRelationships`, `Keys`; the tables read side by side |
| reading | `GET {set}?$select&$filter={pk} gt {last} and {pk} ge {lo} and {pk} lt {hi}&$orderby={pk} asc&$top`; a lookup is selected and read as `_{logical}_value`; `row_get_many` reads 50 ids per request (`{pk} eq a or {pk} eq b …`) |
| writing | `PATCH {set}({id})` (upsert), `POST {set}` (create), `PATCH` with `If-Match: *` (update only), `POST {set}({id})/{navigation}/$ref` (associate); a lookup is `{navigation}@odata.bind: /{set}({id})`; several writes in one `$batch`, each outside a changeset, with `Prefer: odata.continue-on-error`, so a refused row leaves the others written; the parts refused for a reason that passes are sent again |

### The local database

A folder holding a schema in the neutral form (`schema.json`) and its rows (`data.sqlite`), behaving as a Dataverse database does where a migration meets it (`dmt/local/store.py`): it refuses a column the table does not have, a required column left empty, a text longer than its maximum, a value its option set lacks, a lookup to a row that does not exist, a column not valid for create or update, an association made twice; `overriddencreatedon` sets `createdon` on create. It is the database of the method `local`, made of the tables of a database of the workspace as read (its active reading: `dmt local create DIR --from-database DB`), and what the mock Web API serves.

**It answers a FetchXML query too** (`dmt/local/fetchxml.py`, `fetch_run`), as Dataverse answers one where a reader meets it: attributes with their aliases, `all-attributes`, filters of `and` / `or` nested, `link-entity` (`inner`, `outer`, and the links that only keep or drop rows: `in`, `exists`, `any`, `not any`), `order`, `top`, `count` and `page`, `distinct`, aggregates (`count`, `countcolumn`, `sum`, `avg`, `min`, `max`) with `groupby`; the operators of a condition are its `OPERATOR` table (comparisons, `like`, `in`, `between`, `null`, the beginnings and ends of a text, the user, a few of the days). A text is compared without case, a number as a number. What it has no rule for is refused in words (a 400), never answered wrongly. The Rust version answers it the same way, refusal for refusal (rust-common `driver/local_fetch.rs`; the page asked and a record of the Web API as a row: `driver/fetchxml.rs`).

### The mock Web API

`dmt local serve {folder} --port N` serves a local database as the Web API: `WhoAmI`, `RetrieveVersion`, the metadata above (`GlobalOptionSetDefinitions` too), keyset reads with `$select`, `$filter` (`eq ne gt ge lt le and or`, parentheses), `$orderby` on the primary id, `$top`, the writes above and `$batch`, in the shapes and with the error codes Dataverse answers. So the driver is tested over HTTP as it will run, and a whole rehearsal runs against two mocks. **Faults**, for what an execution must survive: `--throttle-every N` (every n-th request answers 429 with `Retry-After`), `--fail-rate` (a share answers 503), `--latency-ms`, `--token` (a bearer token required).

`GET {set}?fetchXml=…` is served by the same function, in the shapes of the Web API: a lookup of the first table as `_{column}_value`, the formatted values when asked for, `morerecords` and the paging cookie of a page that is not the last.

## The apis

`api/system/list`, `database/list | get | create { api? } | update | bind | remove` (a database is answered with what was read from it in short: its name lists, its canvases), `database/connection/add { id, connectionList }`, `database/connection/remove { id, connection }`, `pool/*` ([Connection pools](#connection-pools)), `connection/list | get | create | update | remove`, `connection/secret/set { id, secret }`, `connection/signin/start { id }`, `connection/signin/poll { id, deviceCode }`, `connection/environment/list { id }`, `connection/test { id }` (WhoAmI, the version, the time it took), `connection/method/list` (the methods and kinds of authentication with what each asks, and the option defaults: what a form of the ui is built from).
