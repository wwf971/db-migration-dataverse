<!-- The command line. Parent document: dmt_impl_api.md -->

# The Command Line: Design

`dmt` calls the apis in its own process and prints their answers for a person. With `--json` it prints the answer as every transport gives it, `{ code, message, data }`, for a success and for a failure alike (the exit status is still 0 or not), so a program reading the output reads one shape; `mig-exec log` prints one event per line, which is a stream of events, not an answer. Every command is an api ([dmt_impl_api.md](dmt_impl_api.md)); `dmt call <name> '<json>'` reaches any of them.

## Running it

```sh
main/backend/script-cli/dmt <command>         # from the source; python 3.8+ with pyyaml and requests
DMT_PYTHON=/path/to/python script-cli/dmt …   # another python
python -m dmt <command>                       # with main/backend on PYTHONPATH
```

`ntlm` needs `requests_ntlm`; react-doc is found as [dmt_impl_doc_page.md](dmt_impl_doc_page.md#where-react-doc-is) says. The tests: `cd main/backend && python -m unittest discover -s tests -t .`.

## Commands

```text
dmt [--project DIR] [--json] …
  project init DIR [--name] [--no-doc-page]       project show
  example create DIR [--rows N] [--webapi]
  database list | show ID | add ID [--connection] | bind ID [CONNECTION] | remove ID
  connection list | methods | show ID | add ID --method --url [--auth KIND --auth-field k=v --option k=v]
             secret ID [--password | --client-secret | --token]  ("-" asks without echo)
             signin ID                 a Microsoft account (auth entra-user): prints a code, waits for the sign-in
             test ID | remove ID
  scan list DB | run DB ACTION | tables DB [--text] | table DB TABLE [--live]
  rename PATH NAME
  mig-schema list | show ID | create SOURCE TARGET [--name --table T …] | add ID TABLE … | freeze ID SIDE | check ID | remove ID
  canvas list [--database DB] | show DB ID | create DB [--name --table T …] | add DB ID TABLE … | take DB ID TABLE … | refresh DB ID | main DB ID | duplicate DB ID [--name] | remove DB ID
  graph                               the resources of the project: their paths, what holds them, what they use
  sql translate [FILE | -] [--database DB]   a SELECT statement written as FetchXML (the problems on the error output)
  sql tsql2csharp [FILE | -] [--name NAME] [--out DIR] [--sdk SDK] [--database DB]
                                             T-SQL (a statement, or a batch run by EXEC) as a C# program reading Dataverse: its
                                             steps; with --out, the program written as a folder in DIR
      list | show ID                  the queries kept; one with the FetchXML it becomes
  doc init | serve [--port] | status | stop
  mig-plan derive SCHEMA [--name --into PLAN --option k=v … --dry-run] | list | show ID | remove ID
  mig-exec create PLAN [--name --source-pool --target-pool --max-concurrency]
           list | show ID | bind ID [--source-pool --target-pool --max-concurrency]
           run ID [--until-action --action-limit --detach] | pause ID | exit ID [--note] | done ID ACTION
           outcome ID [--action --outcome] | log ID [--since N --follow] | report ID
  local create DIR --from-database DB                     a local database of the tables read of a database
  local serve DIR [--port --token --throttle-every --fail-rate --latency-ms]   the mock Web API
  serve [--port --token --host]       the apis over http        stdio      the apis over stdin / stdout
  call NAME [JSON]                    any api                   apis       the list of the apis
```

`mig-exec run` in the foreground prints the actions as they start and end; the first ctrl-c pauses (the actions going finish), the second stops them at their next page. Its exit code is 0 when the run completed, paused or reached its scope, 2 otherwise.

## A migration from the command line

```sh
dmt project init ~/mig/legacy-cloud --name "Legacy → Cloud"
cd ~/mig/legacy-cloud
dmt connection add legacy-prod --method webapi --url http://legacy-crm:5555/LegacyOrg --auth ntlm --auth-field domain=CORP --auth-field user=migrator
dmt connection secret legacy-prod --password -
dmt connection add cloud-prod --method webapi --url https://org.crm7.dynamics.com --auth oauth-client-credentials \
    --auth-field tenant=… --auth-field clientId=… --option bypassPlugin=true
dmt connection secret cloud-prod --client-secret -
dmt database add legacy --connection legacy-prod
dmt database add cloud --connection cloud-prod
dmt scan run legacy scan-custom && dmt scan run cloud scan-custom
dmt mig-schema create legacy cloud --name "Legacy → Cloud"     # source, target: the schema's words
dmt mig-schema check <schema>                   # decide what the names could not (the app), check again
dmt mig-plan derive <schema> --name "rehearsal 1"
dmt mig-exec create <plan> --target-pool <pool> && dmt mig-exec run <execution> --action-limit 20
dmt mig-exec run <execution>                    # goes on
dmt mig-exec outcome <execution> --outcome conflict
```
