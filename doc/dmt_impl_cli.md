<!-- The command line. Parent document: dmt_impl_api.md -->

# The Command Line: Design

`dmt` calls the apis in its own process and prints their answers for a person. With `--json` it prints the answer as every transport gives it, `{ code, message, data }`, for a success and for a failure alike (the exit status is still 0 or not), so a program reading the output reads one shape; `mig-exec log` prints one event per line, which is a stream of events, not an answer. Every command is an api ([dmt_impl_api.md](dmt_impl_api.md)); `dmt call <name> '<json>'` reaches any of them.

## Running it

```sh
db-migration/backend/script-cli/dmt <command>    # from the source; python 3.8+ with pyyaml and requests
DMT_PYTHON=/path/to/python script-cli/dmt …      # another python
python -m dmt <command>                          # with db-migration/backend on PYTHONPATH
```

`ntlm` needs `requests_ntlm`; react-doc is found as [dmt_impl_doc_page.md](dmt_impl_doc_page.md#where-react-doc-is) says. The tests: `cd db-migration/backend && python -m unittest discover -s tests -t .`.

## Commands

```text
dmt [--project DIR] [--json] …
  project init DIR [--name] [--no-doc-page]       project show
  example create DIR [--type small|medium] [--webapi]   a new workspace holding an example instance
          add [--type T --webapi] | reset INSTANCE | remove INSTANCE | list
                                                    the examples of the workspace, an instance at a time (dmt_impl_example.md)
  database list | show ID | add ID [--connection] | bind ID [CONNECTION] | remove ID
  connection list | methods | show ID | add ID --method --url [--auth KIND --auth-field k=v --option k=v]
             secret ID [--password | --client-secret | --token]  ("-" asks without echo)
             signin ID                 a Microsoft account (auth entra-user): prints a code, waits for the sign-in
             test ID | remove ID
  scan list DB | run DB ACTION | tables DB [--text] | table DB TABLE [--live]
  rename PATH NAME
  canvas list [--database DB] | show DB ID | create DB [--name --table T …] | add DB ID TABLE … | take DB ID TABLE … | refresh DB ID | main DB ID | duplicate DB ID [--name] | remove DB ID
  graph                               the resources of the project: their paths, what holds them, what they use
  sql translate [FILE | -] [--database DB]   a SELECT statement written as FetchXML (the problems on the error output)
  sql tsql2csharp [FILE | -] [--name NAME] [--out DIR] [--sdk SDK] [--database DB]
                                             T-SQL (a statement, or a batch run by EXEC) as a C# program reading Dataverse: its
                                             steps; with --out, the program written as a folder in DIR
      list | show ID                  the queries kept; one with the FetchXML it becomes
  doc init | serve [--port] | status | stop
  mig-plan list | create SOURCE TARGET [--name --table T …] | show ID [--version V] | add ID TABLE … | tables ID
           save ID [--new --note] | discard ID | versions ID | checkout ID VERSION [--discard]
           option ID k=v … | remove ID          migration plans: one document in versions (dmt_core_mig_plan.md)
  mig-exec create PLAN [--name --source-pool --target-pool --max-concurrency]
           list | show ID | bind ID [--source-pool --target-pool --max-concurrency]
           run ID [--until-action --action-limit --detach] | pause ID | exit ID [--note] | done ID ACTION
           outcome ID [--action --outcome] | log ID [--since N --follow] | report ID
           export ID --out FILE [--plan --exec]     its report as a file, at any moment (dmt_core_mig_exec.md#its-report)
  mig-report list | show KEY [--log]   migration execution reports read from files (file open | import)
  check-plan list | create [--name --mig-plan PLAN] | show ID | remove ID
             param ID [--param P] (--database DB [--connection C | --pool P] | --mig-plan PLAN)
             add ID SOURCE TARGET [--kind row-compare|row-count]     an action for a pair of tables (param.table), its rules proposed
             try ID ACTION [--rows N]                                 an action run now, nothing kept: its receipt
             save ID [--new --note] | discard ID | versions ID | checkout ID VERSION [--discard] | localize ID PARAM
             tables ID | table-copy ID PARAM.TABLE [--into --logical] | table-version ID TABLE [--read --move --note]
  check-exec create PLAN [--name] | list | show ID | run ID [--detach] | pause ID | report ID
             outcome ID ACTION [--outcome --batch] | export ID [--out FILE --container yaml|zip --plan --exec] | remove ID
  check-report list | show KEY [--log]   migration check execution reports read from files
  file kinds | inspect PATH [--tool T] | export KEY PATH [--container yaml|zip] | import PATH [--holder ID] [--name N] (a scope: into the holder named)
       open PATH [--tool T] | list | save KEY [--as PATH --container --overwrite] | discard KEY | close KEY [--discard]
                                      resource files: written, read as a copy, or opened as External (dmt_impl_file.md)
  local create DIR --from-database DB                     a local database of the tables read of a database
  local serve DIR [--port --token --throttle-every --fail-rate --latency-ms]   the mock Web API
  serve [--port --token --host]       the apis over http        stdio      the apis over stdin / stdout
  call NAME [JSON]                    any api                   apis       the list of the apis
```

`mig-exec run` in the foreground prints the actions as they start and end; the first ctrl-c pauses (the actions going finish), the second stops them at their next page. Its exit code is 0 when the run completed, paused or reached its scope, 2 otherwise. `check-exec run` does the same with the batches of a migration check execution, and prints its receipts when it ends; `check-plan try` and `check-exec report` print a receipt as counts, the columns that differ and the first rows of each outcome (`--json`: the receipt itself).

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
dmt mig-plan create legacy cloud --name "Legacy → Cloud"       # source, target: the plan's words; maps proposed from the names
dmt mig-plan show <plan>                        # decide what the names could not (the app), read it again
dmt mig-plan save <plan> --new --note "rehearsal 1"
dmt mig-exec create <plan> --target-pool <pool> && dmt mig-exec run <execution> --action-limit 20
dmt mig-exec run <execution>                    # goes on
dmt mig-exec outcome <execution> --outcome conflict
dmt mig-exec export <execution> --plan --out rehearsal-1.yaml   # its report as a file, with the plan as frozen
dmt check-plan create --mig-plan <plan> --name "after rehearsal 1"   # is every row there, and the same? (chk_impl.md)
dmt check-exec create <migration check plan> && dmt check-exec run <migration check execution>
dmt check-exec report <migration check execution> && dmt check-exec export <migration check execution> --out after-rehearsal-1.yaml
```
