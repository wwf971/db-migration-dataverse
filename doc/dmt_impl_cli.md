<!-- The command line. Parent document: dmt_impl_api.md -->

# The Command Line: Design

`dmt` calls the apis in its own process and prints their answers for a person (`--json`: as they are). Every command is an api ([dmt_impl_api.md](dmt_impl_api.md)); `dmt call <name> '<json>'` reaches any of them.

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
  database list | show ID | add ID [--side --connection --schema-db] | bind ID [CONNECTION] | remove ID
  connection list | methods | show ID | add ID --method --url [--auth KIND --auth-field k=v --option k=v]
             secret ID [--password | --client-secret | --token]  ("-" asks without echo)
             signin ID                 a Microsoft account (auth entra-user): prints a code, waits for the sign-in
             test ID | remove ID
  scan list DB | run DB ACTION | tables DB [--text] | table DB TABLE [--live]
  rename PATH NAME
  schema show | objects | bind OBJECT [--category] | create NAME | items [--kind] | check DB
         import DB TABLE … | copy DOC_PAGE OBJECT [--from-category --to-category]
  canvas list [--database DB] | show DB ID | create DB [--name --table T …] | add DB ID TABLE … | take DB ID TABLE … | refresh DB ID | main DB ID | duplicate DB ID [--name] | remove DB ID
  graph                               the resources of the project: their paths, what holds them, what they use
  sql translate [FILE | -] [--database DB]   a SELECT statement written as FetchXML (the problems on the error output)
      list | show ID                  the queries kept; one with the FetchXML it becomes
  doc init | serve [--port] | status | stop
  plan derive SOURCE TARGET [--category --name --option k=v … --dry-run] | list | show ID | remove ID
  execution create PLAN [--name --max-concurrency --breakpoint STEP|PHASE]
            list | show ID | run ID [--until-step --until-phase --step-limit --breakpoint --detach]
            pause ID | stop ID | log ID [--since N --follow] | dlq ID | report ID
  verification create EXECUTION [--sample-rate] | list EXECUTION | show | run | pause | report EXECUTION ID
  local create DIR --from-schema DB [--category]          a local database from the migration schema
  local serve DIR [--port --token --throttle-every --fail-rate --latency-ms]   the mock Web API
  serve [--port --token --host]       the apis over http        stdio      the apis over stdin / stdout
  call NAME [JSON]                    any api                   apis       the list of the apis
```

`execution run` in the foreground prints the steps as they start and end; the first ctrl-c pauses (the tasks in flight finish), the second stops. Its exit code is 0 when the run completed, paused or reached its scope, 2 otherwise.

## A migration from the command line

```sh
dmt project init ~/mig/legacy-cloud --name "Legacy → Cloud"
cd ~/mig/legacy-cloud
dmt connection add legacy-prod --method webapi --url http://legacy-crm:5555/LegacyOrg --auth ntlm --auth-field domain=CORP --auth-field user=migrator
dmt connection secret legacy-prod --password -
dmt connection add cloud-prod --method webapi --url https://org.crm7.dynamics.com --auth oauth-client-credentials \
    --auth-field tenant=… --auth-field clientId=… --option bypassPlugin=true
dmt connection secret cloud-prod --client-secret -
dmt database add legacy --side source --connection legacy-prod
dmt database add cloud --side target --connection cloud-prod
dmt schema create "データベース移行"          # or schema bind / schema copy, then edit it in the doc page
dmt scan run legacy scan-migration && dmt scan run cloud scan-migration
dmt schema check cloud
dmt plan derive legacy cloud --name "rehearsal 1"
dmt execution create <plan> && dmt execution run <execution> --until-phase extract
dmt execution run <execution>                 # resumes
dmt verification create <execution> && dmt verification run <execution> <verification>
```
