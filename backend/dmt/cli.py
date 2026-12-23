"""The command line (doc/dmt_impl_cli.md): every command is an api of the registry called in the
process, its answer printed for a person (or as JSON with --json). `dmt call <name> '<json>'` reaches
any api; `dmt serve` and `dmt stdio` offer them all to another process.

    dmt [--project DIR] [--json] <group> <command> ...
"""
from __future__ import annotations

import argparse
import getpass
import json
import os
import sys
import time
from typing import Any, List, Optional

from dmt.api.registry import ApiContext, api_call


class CliError(Exception):
    # code, data: of the answer of the api that failed, for --json, which prints the answer as it is
    def __init__(self, message: str, code: int = -1, data: Any = None):
        super().__init__(message)
        self.code = code
        self.data = data


def _option_parse(item_list: Optional[List[str]]) -> dict:
    out = {}
    for item in item_list or []:
        key, _, value = item.partition('=')
        if not _:
            raise CliError(f'an option is key=value: {item}')
        try:
            out[key] = json.loads(value)
        except ValueError:
            out[key] = value
    return out


def _print_table(row_list: List[dict], column_list: List[str]) -> None:
    if not row_list:
        print('(none)')
        return
    width = {col: max(len(col), *(len(str(row.get(col, '') if row.get(col) is not None else '')) for row in row_list)) for col in column_list}
    print('  '.join(col.ljust(width[col]) for col in column_list))
    for row in row_list:
        print('  '.join(str(row.get(col, '') if row.get(col) is not None else '').ljust(width[col]) for col in column_list))


class Cli:
    def __init__(self, args):
        self.args = args
        self.ctx = ApiContext(os.path.abspath(args.project) if args.project else None, caller='cli')

    def call(self, api_name: str, **param) -> Any:
        answer = api_call(api_name, {key: value for key, value in param.items() if value is not None}, self.ctx)
        if answer['code'] != 0:
            raise CliError(f'{api_name}: {answer["message"]}', answer['code'], answer.get('data'))
        return answer['data']

    # --json: the answer as every transport gives it, { code, message, data }, so a program reading the
    # output reads one shape for a success and a failure (main prints the failure). without it: for a person
    def out(self, data: Any, human=None) -> None:
        if self.args.json:
            print(json.dumps({'code': 0, 'message': '', 'data': data}, ensure_ascii=False, indent=1))
        elif human is None:
            print(json.dumps(data, ensure_ascii=False, indent=1))
        else:
            human(data)

    # a command that answers nothing: --json still prints that it was done
    def done(self) -> None:
        if self.args.json:
            self.out(None)


def _progress_printer():
    last = {'time': 0.0}

    def on_event(event: dict) -> None:
        kind = event.get('type')
        stamp = event.get('time', '')[11:19]
        if kind == 'step-start':
            print(f'{stamp}  start  {event["stepId"]}  ({len(event.get("taskIdList") or [])} tasks)', flush=True)
        elif kind == 'step-done':
            stat = event.get('stat') or {}
            text = ', '.join(f'{key} {value}' for key, value in stat.items() if not isinstance(value, (dict, list)))
            print(f'{stamp}  done   {event["stepId"]}  {text}', flush=True)
        elif kind == 'task-fail':
            print(f'{stamp}  fail   {event["stepId"]} / {event["taskId"]} (attempt {event.get("attempt")}): {event.get("error")}', flush=True)
        elif kind == 'step-fail':
            print(f'{stamp}  FAILED {event["stepId"]}: {event.get("error")}', flush=True)
        elif kind in ('run-start', 'run-end', 'run-interrupted', 'breakpoint', 'run-pause-request', 'run-stop-request'):
            rest = {key: value for key, value in event.items() if key in ('reason', 'error', 'runId', 'stepId', 'by') and value}
            print(f'{stamp}  {kind}  {json.dumps(rest, ensure_ascii=False)}', flush=True)
        elif kind == 'task-done' and time.time() - last['time'] > 2:
            last['time'] = time.time()
            result = event.get('result') or {}
            print(f'{stamp}  …      {event["stepId"]} / {event["taskId"]}  {result.get("rowCount", "")} rows', flush=True)
    return on_event


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog='dmt', description='db-migration-tool: migrate between two Dataverse databases, by a migration plan and its executions; and the migration check (doc/dmt_core.md)')
    parser.add_argument('--project', help='the folder of the project (default: the one holding the current folder)')
    parser.add_argument('--json', action='store_true', help='print answers as JSON')
    sub = parser.add_subparsers(dest='group')

    p = sub.add_parser('project', help='the project').add_subparsers(dest='command')
    one = p.add_parser('init', help='a new project in a folder')
    one.add_argument('dir')
    one.add_argument('--name', default='')
    one.add_argument('--description', default='')
    one.add_argument('--no-doc-page', action='store_true')
    p.add_parser('show')

    p = sub.add_parser('example', help='example data: types of example, instances of them added to the workspace (small-1, medium-2), reset, removed whole').add_subparsers(dest='command')
    one = p.add_parser('create', help='a new workspace in DIR holding an instance of an example')
    one.add_argument('dir')
    one.add_argument('--type', default='small', help='the type of example: small, medium (dmt example list)')
    one.add_argument('--webapi', action='store_true', help='reach the databases through the mock Web API (dmt local serve) instead of directly')
    one = p.add_parser('add', help='an instance of a type of example added to the workspace (as many as wanted)')
    one.add_argument('--type', default='small', help='the type of example: small, medium (dmt example list)')
    one.add_argument('--webapi', action='store_true', help='reach the databases through the mock Web API (dmt local serve) instead of directly')
    for name, text in (('reset', 'an example instance removed and made again as it was made'), ('remove', 'an example instance taken away whole, whatever was changed in it')):
        one = p.add_parser(name, help=text)
        one.add_argument('instance', help='the instance: small-1, medium-2 (dmt example list)')
    p.add_parser('list', help='the types of example, and the instances the workspace holds')

    p = sub.add_parser('database', help='databases').add_subparsers(dest='command')
    p.add_parser('list')
    one = p.add_parser('show')
    one.add_argument('id')
    one = p.add_parser('add')
    one.add_argument('id')
    one.add_argument('--name', default='')
    one.add_argument('--description', default='')
    one.add_argument('--connection', default='')
    one = p.add_parser('bind')
    one.add_argument('id')
    one.add_argument('connection', nargs='?')
    one = p.add_parser('remove')
    one.add_argument('id')

    p = sub.add_parser('connection', help='connections and their secrets').add_subparsers(dest='command')
    p.add_parser('list')
    p.add_parser('methods')
    one = p.add_parser('show')
    one.add_argument('id')
    one = p.add_parser('add')
    one.add_argument('id')
    one.add_argument('--method', default='webapi')
    one.add_argument('--url', default='')
    one.add_argument('--name', default='')
    one.add_argument('--api-version', default='9.2')
    one.add_argument('--auth', default='none', help='none, entra-user, oauth-client-credentials, ntlm, basic, bearer')
    one.add_argument('--auth-field', action='append', help='key=value of auth (user, domain, tenant, clientId, scope)')
    one.add_argument('--option', action='append', help='key=value (maxConcurrency, pageSize, useBatchRequest, bypassPlugin ...)')
    one = p.add_parser('secret', help='store a secret: --password, --client-secret, --token; "-" asks for it')
    one.add_argument('id')
    one.add_argument('--password')
    one.add_argument('--client-secret')
    one.add_argument('--token')
    one = p.add_parser('signin', help='signs in with a Microsoft account (auth entra-user): a code to type on its page')
    one.add_argument('id')
    one = p.add_parser('test')
    one.add_argument('id')
    one = p.add_parser('remove')
    one.add_argument('id')

    p = sub.add_parser('scan', help='what is read from a database: the names of its tables, its option sets, tables into a canvas').add_subparsers(dest='command')
    one = p.add_parser('list', help='the scans of a database, each with what it made last')
    one.add_argument('database')
    one = p.add_parser('run', help='a scan run now: scan-table-list, scan-choice-list, scan-all, scan-custom, scan-system, scan-intersect, scan-plan')
    one.add_argument('database')
    one.add_argument('action')
    one = p.add_parser('tables', help='the names of the tables as they were listed last')
    one.add_argument('database')
    one.add_argument('--text', default='')
    one = p.add_parser('table', help='one table with its columns: as read last, or (--live) read now')
    one.add_argument('database')
    one.add_argument('table')
    one.add_argument('--live', action='store_true')

    one = sub.add_parser('rename', help='a resource given another name, by its path (dmt graph)')
    one.add_argument('path')
    one.add_argument('name')

    p = sub.add_parser('canvas', help='canvases: tables of a database looked at together').add_subparsers(dest='command')
    one = p.add_parser('list')
    one.add_argument('--database')
    one = p.add_parser('show')
    one.add_argument('database')
    one.add_argument('id')
    one = p.add_parser('create')
    one.add_argument('database')
    one.add_argument('--name', default='')
    one.add_argument('--table', action='append')
    one = p.add_parser('add', help='tables read from the database now and put on a canvas')
    one.add_argument('database')
    one.add_argument('id')
    one.add_argument('table', nargs='+')
    one = p.add_parser('take', help='tables taken off a canvas')
    one.add_argument('database')
    one.add_argument('id')
    one.add_argument('table', nargs='+')
    one = p.add_parser('refresh', help='a canvas read again from the database: a new version, with what changed')
    one.add_argument('database')
    one.add_argument('id')
    one = p.add_parser('duplicate')
    one.add_argument('database')
    one.add_argument('id')
    one.add_argument('--name', default='')
    one = p.add_parser('remove')
    one.add_argument('database')
    one.add_argument('id')

    sub.add_parser('graph', help='the resources of the project: their paths, what holds them, what they use')

    p = sub.add_parser('sql', help='SQL to FetchXML: a SELECT statement translated, the queries kept').add_subparsers(dest='command')
    one = p.add_parser('translate', help='a SELECT statement written as FetchXML: from a file, or from stdin (-)')
    one.add_argument('file', nargs='?', default='-')
    one.add_argument('--database', help='a database of the project whose names, as read last, are looked up')
    one = p.add_parser('tsql2csharp', help='T-SQL (a statement, or a batch run by EXEC) as a C# program reading Dataverse: its steps, and with --out its folder')
    one.add_argument('file', nargs='?', default='-')
    one.add_argument('--name', default='', help='what the program is called')
    one.add_argument('--out', help='a folder there is: the program is written as a folder in it')
    one.add_argument('--sdk', choices=['dataverse-client', 'xrm-tooling'], help='the SDK the program connects with (.NET 8 online; .NET Framework 4.8 on-premises and online)')
    one.add_argument('--database', help='a database of the project whose names, as read last, are looked up')
    p.add_parser('list', help='the queries kept, with their groups')
    one = p.add_parser('show', help='a query kept: its text and the FetchXML it becomes')
    one.add_argument('id')

    p = sub.add_parser('doc', help='the doc page of the project').add_subparsers(dest='command')
    p.add_parser('init')
    one = p.add_parser('serve', help='starts react-doc dev on it (in the background)')
    one.add_argument('--port', type=int)
    p.add_parser('status')
    p.add_parser('stop')

    p = sub.add_parser('mig-plan', help='migration plans: one document in versions (doc/dmt_core_mig_plan.md)').add_subparsers(dest='command')
    p.add_parser('list')
    one = p.add_parser('create', help='a plan of two databases: a table map per table of the source (default: its custom tables found by name in the target)')
    one.add_argument('source')
    one.add_argument('target')
    one.add_argument('--name', default='')
    one.add_argument('--table', action='append', help='a table of the source to map')
    one = p.add_parser('show', help='the plan as resolved: its table maps, what it compiles to, its problems')
    one.add_argument('id')
    one.add_argument('--version', default='', help='a version alone (v2), read only')
    one = p.add_parser('add', help='table maps added for tables of the source')
    one.add_argument('id')
    one.add_argument('table', nargs='+')
    one = p.add_parser('save', help='its changes saved: into the version read, or as a new version (--new)')
    one.add_argument('id')
    one.add_argument('--new', action='store_true')
    one.add_argument('--note', default='')
    one = p.add_parser('discard')
    one.add_argument('id')
    one = p.add_parser('versions')
    one.add_argument('id')
    one = p.add_parser('checkout')
    one.add_argument('id')
    one.add_argument('version')
    one.add_argument('--discard', action='store_true')
    one = p.add_parser('tables', help='its own tables: where each is assumed to be, versions, what reads it, against its database')
    one.add_argument('id')
    one = p.add_parser('option', help='its options: key=value (rangeCount, pageSize, maxConcurrency, retryMax ...)')
    one.add_argument('id')
    one.add_argument('option', nargs='+')
    one = p.add_parser('remove')
    one.add_argument('id')

    p = sub.add_parser('mig-exec', help='migration executions').add_subparsers(dest='command')
    one = p.add_parser('create')
    one.add_argument('plan')
    one.add_argument('--name', default='')
    one.add_argument('--source-pool')
    one.add_argument('--target-pool')
    one.add_argument('--max-concurrency', type=int)
    p.add_parser('list')
    one = p.add_parser('show')
    one.add_argument('id')
    one = p.add_parser('bind', help='what works each side from the next run on')
    one.add_argument('id')
    one.add_argument('--source-pool')
    one.add_argument('--target-pool')
    one.add_argument('--max-concurrency', type=int)
    one = p.add_parser('run', help='runs or goes on; ctrl-c pauses (the actions end at their next page)')
    one.add_argument('id')
    one.add_argument('--until-action')
    one.add_argument('--action-limit', type=int)
    one.add_argument('--detach', action='store_true', help='in a process of its own')
    for name in ('pause', 'report'):
        one = p.add_parser(name)
        one.add_argument('id')
    one = p.add_parser('export', help='its report written as a file, at any moment: with the plan as frozen (--plan), with the execution as it was (--exec: a zip)')
    one.add_argument('id')
    one.add_argument('--plan', action='store_true')
    one.add_argument('--exec', action='store_true')
    one.add_argument('--out', required=True, help='the file written')
    one = p.add_parser('exit', help='ended by a person: no run after it')
    one.add_argument('id')
    one.add_argument('--note', default='')
    one = p.add_parser('done', help='a manual action said done')
    one.add_argument('id')
    one.add_argument('action')
    one = p.add_parser('outcome', help='the outcomes of records')
    one.add_argument('id')
    one.add_argument('--action')
    one.add_argument('--outcome', choices=['created', 'same', 'conflict', 'failed'])
    one = p.add_parser('log')
    one.add_argument('id')
    one.add_argument('--since', type=int, default=0)
    one.add_argument('--follow', action='store_true')

    p = sub.add_parser('mig-report', help='migration execution reports read from packs (dmt file open | dmt pack import)').add_subparsers(dest='command')
    p.add_parser('list')
    one = p.add_parser('show')
    one.add_argument('key')
    one.add_argument('--log', action='store_true', help='the log of what its runs did')

    p = sub.add_parser('check-plan', help='migration check plans: the rows of source tables looked for in target tables (doc/chk_impl.md)').add_subparsers(dest='command')
    p.add_parser('list')
    one = p.add_parser('create', help='a plan: empty, or from a migration plan (an action per table map)')
    one.add_argument('--name', default='')
    one.add_argument('--mig-plan', default='', help='a migration plan: its two databases and itself become the parameters')
    for name in ('show', 'remove'):
        one = p.add_parser(name)
        one.add_argument('id')
    one = p.add_parser('param', help='a parameter added or replaced: a database with what it is reached through, or a migration plan')
    one.add_argument('id')
    one.add_argument('--param', default='', help='the id of the parameter (source, target, migration …)')
    one.add_argument('--database')
    one.add_argument('--connection')
    one.add_argument('--pool')
    one.add_argument('--mig-plan')
    one = p.add_parser('add', help='an action for a pair of tables, its rules proposed from the names of the columns')
    one.add_argument('id')
    one.add_argument('source', help='param.table of the source, as source.new_area')
    one.add_argument('target', help='param.table of the target')
    one.add_argument('--kind', default='row-compare', choices=['row-compare', 'row-count'])
    one = p.add_parser('try', help='an action run now, nothing kept: its receipt')
    one.add_argument('id')
    one.add_argument('action')
    one.add_argument('--rows', type=int, help='the first rows alone')
    one = p.add_parser('save', help='the changes saved: into the version checked out, or --new as a new version')
    one.add_argument('id')
    one.add_argument('--new', action='store_true', help='as a new version, the head from then on')
    one.add_argument('--note', default='')
    one = p.add_parser('discard', help='the changes not saved thrown away')
    one.add_argument('id')
    one = p.add_parser('versions', help='the versions of a plan, the latest first')
    one.add_argument('id')
    one = p.add_parser('checkout', help='a version checked out: v{number} or its id')
    one.add_argument('id')
    one.add_argument('version')
    one.add_argument('--discard', action='store_true', help='throwing away the changes not saved')
    one = p.add_parser('localize', help='what the plan takes from a parameter copied into it (a database: the option sets its tables use and its scopes; a migration plan: its rules and mappings)')
    one.add_argument('id')
    one.add_argument('param')
    one = p.add_parser('tables', help='the tables of a plan: where each is assumed to be, its versions, what reads it, what it is against its database as read')
    one.add_argument('id')
    one = p.add_parser('table-copy', help='a table copied into the plan: param.table of its database as read, assumed to be in --into (another database parameter; not said: the same)')
    one.add_argument('id')
    one.add_argument('table', help='param.table, as target.new_area')
    one.add_argument('--into', default='', help='the database parameter the copy is assumed to be in')
    one.add_argument('--logical', default='', help='the logical name of the copy')
    one = p.add_parser('table-version', help='a new version of a table of the plan: the latest copied, or --read copied again from its database as read; --move: its actions read it')
    one.add_argument('id')
    one.add_argument('table', help='the id of the table')
    one.add_argument('--read', action='store_true')
    one.add_argument('--move', action='store_true')
    one.add_argument('--note', default='')

    p = sub.add_parser('check-exec', help='migration check executions: a migration check plan frozen and run, its report').add_subparsers(dest='command')
    one = p.add_parser('create')
    one.add_argument('plan')
    one.add_argument('--name', default='')
    one = p.add_parser('derive', help='an execution derived from another: the rows of some outcomes it found, checked again in the plan it froze')
    one.add_argument('id')
    one.add_argument('--outcome', default='', help='the outcomes whose rows are checked again, by commas (default: different, missing, ambiguous, failed)')
    one.add_argument('--action', default='', help='the actions, by commas (default: every one holding such rows, and a row count that differed)')
    one.add_argument('--name', default='')
    one.add_argument('--preview', action='store_true', help='what would be made, nothing made')
    p.add_parser('list')
    one = p.add_parser('run', help='runs or goes on; ctrl-c pauses (the batches going are done again by the next run)')
    one.add_argument('id')
    one.add_argument('--detach', action='store_true', help='in a process of its own')
    for name in ('show', 'pause', 'report', 'remove'):
        one = p.add_parser(name)
        one.add_argument('id')
    one = p.add_parser('export', help='the report written as a file of its own, at any moment (complete or not): to --out, else into the export folder')
    one.add_argument('id')
    one.add_argument('--plan', action='store_true', help='with the plan as the execution froze it')
    one.add_argument('--exec', action='store_true', help='with the execution as it was and its run folder (every row\'s outcome): a zip')
    one.add_argument('--out', default='', help='the file to write (.yaml or .zip); its file before kept as {name}-back')
    one.add_argument('--container', choices=['yaml', 'zip'], help='not said: what --out says, else a zip with the execution, else YAML')
    one = p.add_parser('outcome', help='the outcomes of the rows of an action')
    one.add_argument('id')
    one.add_argument('action')
    one.add_argument('--outcome', choices=['same', 'different', 'missing', 'ambiguous', 'failed'])
    one.add_argument('--batch', type=int)

    p = sub.add_parser('check-report', help='migration check execution reports read from packs (open one: dmt file open <pack>; or dmt pack import <pack>)').add_subparsers(dest='command')
    p.add_parser('list')
    one = p.add_parser('show', help='a report: its state, its actions, its runs, the errors met')
    one.add_argument('key')
    one.add_argument('--log', action='store_true', help='the log of what its runs did, too')

    p = sub.add_parser('pack', help='packs: whatever is handed on as a file, of one resource or many, locked or not (doc/dmt_impl_pack.md)').add_subparsers(dest='command')
    one = p.add_parser('export', help='resources written as one pack (a zip), in the order given; --yaml: each as a YAML file of its own in a folder, no pack')
    one.add_argument('path', help='the pack; with --yaml, the folder the files are written into')
    one.add_argument('ref', nargs='+', help='each resource as {kind}:{id} (connection:c1 check-plan:hoa1…); with --yaml, {kind}:{id}={file name} names its file')
    one.add_argument('--name', default='', help='the name of the pack')
    one.add_argument('--lock', action='store_true', help='the pack locked: the hash of every file kept in it, never changed again')
    one.add_argument('--yaml', action='store_true', help='no pack: each resource written as a YAML file of its own (its resource file) into the folder at path')
    one.add_argument('--overwrite', action='store_true', help='with --yaml: a file of the same name in the folder is written over (refused without)')
    one = p.add_parser('inspect', help='what a pack holds, each thing against the workspace, and whether a locked pack holds; nothing written')
    one.add_argument('path')
    one = p.add_parser('import', help='what a pack holds taken in (a resource here is never replaced: one different is taken in beside it)')
    one.add_argument('path')
    one.add_argument('--holder', default='', help='the database or plan a scope of it is taken into')
    one = p.add_parser('check', help='whether a pack is locked, and a locked one whether its files hold')
    one.add_argument('path')
    one = p.add_parser('lock', help='an unlocked pack locked where it lies, for good')
    one.add_argument('path')
    one = p.add_parser('unlocked-copy', help='an unlocked copy of a locked pack, written to another file')
    one.add_argument('path')
    one.add_argument('target')

    p = sub.add_parser('file', help='packs opened as External: worked on where the file is (doc/dmt_impl_file.md)').add_subparsers(dest='command')
    p.add_parser('kinds', help='the kinds a pack may hold, and the tools taking each')
    one = p.add_parser('open', help='a pack opened as External: worked on where it is, changes in {name}-temp until saved')
    one.add_argument('path')
    one.add_argument('--tool', default='')
    p.add_parser('list', help='the files open as External')
    one = p.add_parser('save', help='the pack of a resource open as External written ({name}-back keeps the file before); --as: another file')
    one.add_argument('key')
    one.add_argument('--as', dest='path_as', default='')
    one.add_argument('--overwrite', action='store_true', help='over a file changed on the disk since it was read')
    one = p.add_parser('lock', help='the pack of a resource open as External locked where it lies, for good')
    one.add_argument('key')
    one = p.add_parser('discard', help='what is not saved thrown away: read again from the file')
    one.add_argument('key')
    one = p.add_parser('close', help='the file forgotten here (refused with changes not saved unless --discard)')
    one.add_argument('key')
    one.add_argument('--discard', action='store_true')

    p = sub.add_parser('local', help='local databases: rehearsals, tests').add_subparsers(dest='command')
    one = p.add_parser('create', help='a local database whose tables are those read of a database of the workspace')
    one.add_argument('dir')
    one.add_argument('--from-database', required=True, help='the database whose readings give the tables')
    one = p.add_parser('serve', help='the mock Web API over a local database')
    one.add_argument('dir')
    one.add_argument('--port', type=int, default=0)
    one.add_argument('--token')
    one.add_argument('--throttle-every', type=int, default=0)
    one.add_argument('--fail-rate', type=float, default=0)
    one.add_argument('--latency-ms', type=float, default=0)

    one = sub.add_parser('serve', help='the api over http (what the ui uses)')
    one.add_argument('--port', type=int, default=0)
    one.add_argument('--token')
    one.add_argument('--host', default='127.0.0.1')
    sub.add_parser('stdio', help='the api over stdin / stdout, a JSON call per line')
    one = sub.add_parser('call', help='any api by its name')
    one.add_argument('name')
    one.add_argument('param', nargs='?', default='{}')
    sub.add_parser('apis', help='the apis')
    return parser


def _file_state_print(d: dict) -> None:
    state = 'changes not saved' if d.get('isUnsaved') else 'saved'
    if d.get('isChangedOnDisk'):
        state += ' · changed on the disk' if not d.get('isMissing') else ' · gone from the disk'
    print(f'{d.get("kindLabel")} {d.get("name")} ({d.get("key")}) at {d.get("resourcePath")}: {d.get("path")} [{d.get("container")}] {state}')


def _integrity_print(integrity: dict) -> None:
    if not integrity.get('isLocked'):
        print(f'not locked · hash {integrity["packHash"]}')
    elif integrity.get('isIntact'):
        print(f'locked {integrity.get("lockTime")} · intact · hash {integrity["packHash"]}')
    else:
        print(f'LOCKED {integrity.get("lockTime")} AND CHANGED SINCE: ' + '; '.join(integrity.get('problemList') or []))


def _pack_command(cli: Cli, command: str) -> int:
    a = cli.args
    if command == 'export':
        entry_list = []
        for ref in a.ref:
            kind, _, rid = ref.partition(':')
            rid, _, file_name = rid.partition('=') if a.yaml else (rid, '', '')
            entry_list.append({'type': 'resource', 'kind': kind, 'id': rid, **({'fileName': file_name} if file_name else {})})
        if a.yaml:
            cli.out(cli.call('pack/export', entryList=entry_list, isYaml=True, isLocked=a.lock, isOverwrite=a.overwrite, path=os.path.abspath(a.path)),
                    lambda d: print(f'{d["entryCount"]} written into {d["path"]}: {", ".join(one["fileName"] for one in d["fileList"])}'))
            return 0
        cli.out(cli.call('pack/export', entryList=entry_list, name=a.name, isLocked=a.lock, path=os.path.abspath(a.path)),
                lambda d: (print(f'{d["entryCount"]} written to {d["path"]}' + (f'; the file before kept as {d["backPath"]}' if d.get('backPath') else '')), _integrity_print(d['integrity'])))
    elif command == 'inspect':
        cli.out(cli.call('pack/inspect', path=os.path.abspath(a.path)),
                lambda d: (_integrity_print(d['integrity']), _print_table(d['entryList'], ['type', 'kind', 'key', 'name', 'state', 'why'])))
    elif command == 'import':
        cli.out(cli.call('pack/import', path=os.path.abspath(a.path), **({'holder': a.holder} if a.holder else {})),
                lambda d: (_integrity_print(d['integrity']), _print_table(d['importedList'], ['kind', 'id', 'name', 'state', 'path']), [print(note) for note in d['noteList']]))
    elif command == 'check':
        cli.out(cli.call('pack/integrity', path=os.path.abspath(a.path)), _integrity_print)
    elif command == 'lock':
        cli.out(cli.call('pack/lock', path=os.path.abspath(a.path)), lambda d: _integrity_print(d['integrity']))
    elif command == 'unlocked-copy':
        cli.out(cli.call('pack/unlocked-copy', path=os.path.abspath(a.path), targetPath=os.path.abspath(a.target)),
                lambda d: (print(f'an unlocked copy written to {d["path"]}'), _integrity_print(d['integrity'])))
    return 0


def _file_command(cli: Cli, command: str) -> int:
    a = cli.args
    if command == 'kinds':
        cli.out(cli.call('file/kind/list'), lambda d: _print_table([{**one, 'toolList': ', '.join(one['toolList'])} for one in d['kindList']],
                                                                  ['kind', 'label', 'pathPrefix', 'toolList', 'container', 'isExternal']))
    elif command == 'open':
        cli.out(cli.call('file/open', path=os.path.abspath(a.path), **({'tool': a.tool} if a.tool else {})), _file_state_print)
    elif command == 'list':
        cli.out(cli.call('file/list'), lambda d: [_file_state_print(one) for one in d['fileList']] or print('no file is open'))
    elif command == 'save':
        param = {'key': a.key, 'isOverwrite': a.overwrite, **({'path': os.path.abspath(a.path_as)} if a.path_as else {})}
        cli.out(cli.call('file/save', **param), _file_state_print)
    elif command == 'lock':
        cli.out(cli.call('file/lock', key=a.key), _file_state_print)
    elif command == 'discard':
        cli.out(cli.call('file/discard', key=a.key), _file_state_print)
    elif command == 'close':
        cli.out(cli.call('file/close', key=a.key, isDiscarded=a.discard), lambda d: print(f'{d["path"]} closed'))
    return 0


def run_command(cli: Cli) -> int:
    a = cli.args
    group, command = a.group, getattr(a, 'command', None)
    if group == 'call':
        try:
            param = json.loads(a.param)
        except ValueError as error:
            answer = {'code': -1, 'data': None, 'message': f'the parameters are a JSON object: {error}'}
        else:
            answer = api_call(a.name, param, cli.ctx)
        print(json.dumps(answer, ensure_ascii=False, indent=1))
        return 0 if answer['code'] == 0 else 1
    if group == 'apis':
        data = cli.call('api/list')
        cli.out(data, lambda d: _print_table([{'name': one['name'], 'description': one['description']} for one in d['apiList']], ['name', 'description']))
        return 0
    if group == 'serve':
        from dmt.api.transport import http_serve
        # a backend serving a window: one window of the data folder writes at a time (dmt/core/app_instance.py)
        from dmt.core.app_instance import instance_start
        from dmt.core.home import home_dir
        instance_start(home_dir())
        http_serve(a.port, a.token or os.environ.get('DMT_TOKEN'), cli.ctx.project_root, a.host)
        return 0
    if group == 'stdio':
        from dmt.api.transport import stdio_serve
        stdio_serve(cli.ctx.project_root)
        return 0
    if group == 'project':
        if command == 'init':
            data = cli.call('project/init', dir=a.dir, name=a.name, description=a.description, isDocPage=not a.no_doc_page)
            cli.out(data, lambda d: print(f'created the project {d["project"]["name"]} in {d["project"]["root"]}'))
        else:
            cli.out(cli.call('project/get'))
        return 0
    if group == 'example':
        if command == 'create':
            data = cli.call('example/create', dir=a.dir, type=a.type, isWebApi=bool(a.webapi))
        elif command == 'add':
            data = cli.call('example/add', type=a.type, isWebApi=bool(a.webapi))
        elif command == 'reset':
            data = cli.call('example/reset', instance=a.instance)
        elif command == 'remove':
            data = cli.call('example/remove', instance=a.instance)
            cli.out(data, lambda d: print(f'removed: the example {d["instance"]}, {d["removedCount"]} items'))
            return 0
        else:
            def show(d):
                for one in d['typeList']:
                    print(f'type {one["id"]:<8} {one["what"]}')
                for one in d['instanceList']:
                    print(f'{one["instance"]:<12} {one["label"]:<10} {one["resourceCount"]:>3} resources  made {one.get("timeMade") or "?"}'
                          f'{"" if one["isComplete"] else "  (not finished)"}{"  (mock Web API)" if one["isWebApi"] else ""}')
                if not d['instanceList']:
                    print('no example in the workspace: dmt example add --type small')
            cli.out(cli.call('example/list'), show)
            return 0
        cli.out(data, lambda d: [print(line) for line in d.get('stepList', [])])
        return 0
    if group == 'database':
        if command == 'list':
            data = cli.call('database/list')
            cli.out(data, lambda d: _print_table([{**one, 'tables': (one.get('tableList') or {}).get('count', ''), 'read': one.get('timeRead') or ''} for one in d['databaseList']],
                                                 ['id', 'name', 'partition', 'api', 'connection', 'tables', 'read']))
        elif command == 'show':
            cli.out(cli.call('database/get', id=a.id))
        elif command == 'add':
            cli.out(cli.call('database/create', id=a.id, name=a.name, description=a.description, connection=a.connection))
        elif command == 'bind':
            cli.out(cli.call('database/bind', id=a.id, connection=a.connection))
        elif command == 'remove':
            cli.call('database/remove', id=a.id)
            cli.done()
        return 0
    if group == 'connection':
        if command == 'list':
            data = cli.call('connection/list')
            cli.out(data, lambda d: _print_table([{**one, 'auth': one['auth'].get('kind'), 'database': ','.join(one.get('databaseList') or [])}
                                                  for one in d['connectionList']], ['id', 'name', 'method', 'url', 'auth', 'database']))
        elif command == 'methods':
            cli.out(cli.call('connection/method/list'))
        elif command == 'show':
            cli.out(cli.call('connection/get', id=a.id))
        elif command == 'add':
            auth = {'kind': a.auth, **_option_parse(a.auth_field)}
            cli.out(cli.call('connection/create', id=a.id, method=a.method, url=a.url, name=a.name, apiVersion=a.api_version, auth=auth,
                             option=_option_parse(a.option) or None))
        elif command == 'secret':
            secret = {}
            for key, value in (('password', a.password), ('clientSecret', a.client_secret), ('token', a.token)):
                if value == '-':
                    value = getpass.getpass(f'{key}: ')
                if value is not None:
                    secret[key] = value
            if not secret:
                raise CliError('name a secret: --password, --client-secret or --token ("-" asks)')
            cli.out(cli.call('connection/secret/set', id=a.id, secret=secret), lambda d: print(f'stored: {d["secretState"]}'))
        elif command == 'signin':
            start = cli.call('connection/signin/start', id=a.id)
            print(f'Open {start["verificationUri"]} and type the code {start["userCode"]} (waiting, ctrl-c gives up)', file=sys.stderr)
            deadline = time.time() + start['expiresIn']
            while time.time() < deadline:
                time.sleep(start['interval'])
                answer = cli.call('connection/signin/poll', id=a.id, deviceCode=start['deviceCode'])
                if answer['status'] == 'done':
                    cli.out(answer['connection'], lambda d: print(f'signed in: {d["url"]}'))
                    return 0
            raise CliError('the code expired before the sign-in was finished')
        elif command == 'test':
            cli.out(cli.call('connection/test', id=a.id))
        elif command == 'remove':
            cli.call('connection/remove', id=a.id)
            cli.done()
        return 0
    if group == 'scan':
        if command == 'list':
            data = cli.call('database/action/list', id=a.database)
            cli.out(data, lambda d: _print_table([{'action': one['id'], 'what': one['label'], 'read': (one.get('product') or {}).get('time') or 'never',
                                                   'count': (one.get('product') or {}).get('count', '')} for one in d['actionList']], ['action', 'what', 'read', 'count']))
        elif command == 'run':
            data = cli.call('database/action/run', id=a.database, action=a.action)
            cli.out(data, lambda d: print(f'{d["action"]}: {d["count"]} {"tables read" if d["kind"] == "canvas" else "listed"}'
                                          + (f' into the canvas {d["canvas"]["id"]}' if d.get('canvas') else '')))
        elif command == 'tables':
            data = cli.call('database/table/list', id=a.database)
            word = a.text.lower()
            cli.out(data, lambda d: _print_table([one for one in d['tableList'] if not word or word in one['logical'].lower() or word in (one.get('name') or '').lower()],
                                                 ['logical', 'name', 'entitySet', 'isIntersect', 'isCustom', 'timeRead']))
        elif command == 'table':
            data = cli.call('database/table/get', id=a.database, table=a.table, isLive=a.live)
            cli.out(data, lambda d: _print_table(d['table']['columnList'], ['logical', 'name', 'type', 'isRequired', 'maxLength', 'targetList', 'navigation', 'choice']))
        return 0
    if group == 'file':
        return _file_command(cli, command)
    if group == 'pack':
        return _pack_command(cli, command)
    if group == 'rename':
        cli.out(cli.call('resource/rename', path=a.path, name=a.name))
        return 0
    if group == 'canvas':
        if command == 'list':
            cli.out(cli.call('canvas/list', database=a.database), lambda d: _print_table(d['canvasList'], ['database', 'id', 'name', 'origin', 'tableCount', 'time']))
        elif command == 'show':
            data = cli.call('canvas/get', database=a.database, id=a.id)
            cli.out(data, lambda d: (_print_table(d['tableList'], ['logical', 'name', 'columnCount', 'timeRead', 'isInPlan']),
                                     print('looked up, not on the canvas: ' + (', '.join(one['logical'] for one in d['externalList']) or 'nothing'))))
        elif command == 'create':
            cli.out(cli.call('canvas/create', database=a.database, name=a.name, tableList=a.table))
        elif command in ('add', 'take'):
            data = cli.call('canvas/table/add' if command == 'add' else 'canvas/table/remove', database=a.database, id=a.id, tableList=a.table)
            cli.out(data, lambda d: _print_table(d['tableList'], ['logical', 'name', 'columnCount', 'timeRead', 'isInPlan']))
        elif command == 'refresh':
            data = cli.call('canvas/refresh', database=a.database, id=a.id)
            cli.out(data, lambda d: print(f'{d["canvas"]["name"]}: {d["canvas"]["tableCount"]} tables read {d["canvas"]["time"]}; changed: {(d["changeList"] or [{}])[0].get("count", 0)}'))
        elif command == 'duplicate':
            cli.out(cli.call('canvas/duplicate', database=a.database, id=a.id, name=a.name))
        elif command == 'remove':
            cli.out(cli.call('canvas/remove', database=a.database, id=a.id))
        return 0
    if group == 'sql':
        return _sql_command(cli, command)
    if group == 'graph':
        data = cli.call('project/graph')
        use_by = {}
        for edge in data['edgeList']:
            use_by.setdefault(edge['source'], []).append(f'{edge["label"]} {edge["target"]}')
        cli.out(data, lambda d: _print_table([{**one, 'uses': ', '.join(use_by.get(one['path'], []))} for one in d['nodeList']], ['path', 'kind', 'label', 'status', 'uses']))
        return 0
    if group == 'doc':
        name = {'init': 'doc/init', 'serve': 'doc/server/start', 'status': 'doc/server/status', 'stop': 'doc/server/stop'}[command]
        param = {'port': a.port} if command == 'serve' else {}
        cli.out(cli.call(name, **param))
        return 0
    if group == 'mig-plan':
        if command == 'list':
            cli.out(cli.call('mig-plan/list'), lambda d: _print_table([{**one, 'source': (one.get('source') or {}).get('name'), 'target': (one.get('target') or {}).get('name'),
                                                                     'version': (one.get('version') or {}).get('number')} for one in d['planList']],
                                                                    ['id', 'name', 'source', 'target', 'tableMapCount', 'choiceMapCount', 'version', 'partition']))
        elif command == 'create':
            cli.out(cli.call('mig-plan/create', source=a.source, target=a.target, name=a.name, tableList=a.table), _plan_print)
        elif command == 'show':
            cli.out(cli.call('mig-plan/get', id=a.id, version=a.version), _plan_print)
        elif command == 'add':
            cli.out(cli.call('mig-plan/map/add', id=a.id, add={'tableList': a.table}), _plan_print)
        elif command == 'save':
            cli.out(cli.call('mig-plan/save', id=a.id, isNewVersion=a.new, note=a.note), _plan_print)
        elif command == 'discard':
            cli.out(cli.call('mig-plan/discard', id=a.id), _plan_print)
        elif command == 'versions':
            cli.out(cli.call('mig-plan/version/list', id=a.id), lambda d: _print_table(d['versionList'], ['number', 'time', 'note', 'isHead', 'isLocked']))
        elif command == 'checkout':
            cli.out(cli.call('mig-plan/version/checkout', id=a.id, version=a.version, isDiscarded=a.discard), _plan_print)
        elif command == 'tables':
            cli.out(cli.call('mig-plan/table/list', id=a.id), lambda d: _print_table([{**one, 'state': (one.get('state') or {}).get('state'), 'read by': len(one.get('mapList') or [])}
                                                                                     for one in d['tableList']], ['id', 'param', 'logical', 'name', 'version', 'state', 'read by']))
        elif command == 'option':
            cli.out(cli.call('mig-plan/update', id=a.id, patch={'option': _option_parse(a.option)}), _plan_print)
        elif command == 'remove':
            cli.call('mig-plan/remove', id=a.id)
            cli.done()
        return 0
    if group == 'mig-exec':
        return _exec_command(cli, command)
    if group == 'mig-report':
        if command == 'list':
            cli.out(cli.call('mig-report/list'), lambda d: _print_table(d['reportList'], ['key', 'name', 'state', 'reason', 'isComplete', 'isClean', 'time', 'hasPlan', 'hasExec']))
        elif command == 'show':
            data = cli.call('mig-report/get', key=a.key)
            cli.out(data, lambda d: (print(f'{d["name"]}: {d["state"]} {d.get("reason") or ""}  records {d.get("count")}'),
                                     _print_table(d.get('tableList') or [], ['key', 'source', 'target', 'created', 'same', 'conflict', 'failed']),
                                     _print_table(d.get('logList') or [], ['time', 'level', 'text']) if a.log else None))
        return 0
    if group in ('check-plan', 'check-exec', 'check-report'):
        return _check_command(cli, group, command)
    if group == 'local':
        return _local_command(cli, command)
    build_parser().print_help()
    return 1


def _sql_command(cli: Cli, command: str) -> int:
    a = cli.args

    def translation_print(data: dict) -> None:
        if data['fetchXml']:
            print(data['fetchXml'])
        for problem in data['problemList']:
            print(f'{problem["level"]} {problem["line"]}:{problem["column"]} {problem["text"]}', file=sys.stderr)

    if command == 'translate':
        sql = sys.stdin.read() if a.file == '-' else open(a.file, 'r', encoding='utf-8').read()
        data = cli.call('sql2fetchxml/translate', sql=sql, **({'database': a.database} if a.database else {}))
        cli.out(data, translation_print)
        return 0 if data['isOk'] else 1
    if command == 'tsql2csharp':
        sql = sys.stdin.read() if a.file == '-' else open(a.file, 'r', encoding='utf-8').read()
        param = {'sql': sql, 'name': a.name, **({'option': {'sdk': a.sdk}} if a.sdk else {}), **({'database': a.database} if a.database else {})}
        data = cli.call('sql2fetchxml/tsql2csharp/convert', **param)
        if data['isConverted'] and a.out:
            data['export'] = cli.call('sql2fetchxml/tsql2csharp/export', dir=a.out, **param)

        def conversion_print(d: dict) -> None:
            for step in (d['plan'] or {}).get('stepList', []):
                print(f'{step["index"]:>3}  {step["title"]}: {step["text"]}')
            if d.get('export'):
                print(f'{d["export"]["fileCount"]} files written to {d["export"]["dir"]}')
            elif d['isConverted']:
                print('files: ' + ', '.join(file['path'] for file in d['fileList']))
            for problem in d['problemList']:
                print(f'{problem["level"]} {problem["line"]}:{problem["column"]} {problem["text"]}', file=sys.stderr)
        cli.out(data, conversion_print)
        return 0 if data['isConverted'] else 1
    if command == 'list':
        data = cli.call('sql2fetchxml/query/list')
        group_name = {one['id']: one['name'] for one in data['groupList']}
        cli.out(data, lambda d: _print_table([{**one, 'group': group_name.get(one['group'], ''), 'versions': one['versionCount']} for one in d['queryList']],
                                             ['id', 'name', 'group', 'versions', 'time', 'description']))
        return 0
    if command == 'show':
        query = cli.call('sql2fetchxml/query/get', id=a.id)
        data = {'query': query, 'translation': cli.call('sql2fetchxml/translate', sql=query['sql'], **({'database': query['database']} if query['database'] else {}))}
        cli.out(data, lambda d: (print(d['query']['sql'].rstrip() + '\n'), translation_print(d['translation'])))
        return 0
    return 1


def _plan_print(data: dict) -> None:
    version = data.get('version') or {}
    print(f'migration plan {data["id"]}: {data["name"]}  {(data.get("source") or {}).get("name")} → {(data.get("target") or {}).get("name")}  '
          f'v{version.get("number")}{" (changes not saved)" if version.get("isDirty") else ""}  ({data.get("partition")})  runnable: {data.get("isRunnable")}')
    _print_table([{'map': one['id'], 'source': (one.get('tableBySide') or {}).get('source', {}).get('logical'), 'target': (one.get('tableBySide') or {}).get('target', {}).get('logical') or '',
                   'state': one.get('state'), 'match': one.get('match'), **(one.get('count') or {})}
                  for one in data.get('tableMapList') or []], ['map', 'source', 'target', 'state', 'match', 'copy', 'choice', 'const', 'skip', 'undecided'])
    compiled = data.get('compiled') or {}
    print('groups of actions:')
    for group in compiled.get('groupList') or []:
        print(f'  {group["id"]:<36} {len(group["actionIdList"]):>4} actions  after: {", ".join(group.get("dependsOn") or []) or "-"}')
    if data.get('problemList'):
        _print_table(data['problemList'], ['level', 'where', 'message'])


def _exec_print(data: dict) -> None:
    came = data.get('from') or {}
    print(f'execution {data["id"]}: {data.get("name")}  {data["state"]}{" (" + data["reason"] + ")" if data.get("reason") else ""}  '
          f'from {came.get("planName") or came.get("plan")} v{came.get("versionNumber")}{" (changes not saved)" if came.get("isUnsaved") else ""}')
    print(f'  records: {data["count"]}   actions {data["progress"]["actionDone"]}/{data["progress"]["actionTotal"]}')
    for action_id, one in (data.get('actionById') or {}).items():
        if one['status'] != 'pending':
            print(f'    {one["status"]:<8} {action_id:<48} {one.get("count") or ""}' + (f'  ERROR {one["error"]}' if one.get('error') else ''))


def _binding_of(a) -> Optional[dict]:
    out = {}
    for side in ('source', 'target'):
        pool = getattr(a, f'{side}_pool', None)
        if pool:
            out[side] = {'pool': pool}
    return out or None


def _exec_command(cli: Cli, command: str) -> int:
    a = cli.args
    if command == 'create':
        data = cli.call('mig-exec/create', plan=a.plan, name=a.name, binding=_binding_of(a), maxConcurrency=a.max_concurrency)
        cli.out(data, lambda d: print(f'made the execution {d["id"]} in {d["dir"]}'))
    elif command == 'list':
        data = cli.call('mig-exec/list')
        cli.out(data, lambda d: _print_table([{**one, 'progress': f'{(one.get("progress") or {}).get("actionDone", "?")}/{(one.get("progress") or {}).get("actionTotal", "?")}',
                                               'plan': (one.get('from') or {}).get('planName')} for one in d['execList']],
                                             ['id', 'name', 'state', 'reason', 'progress', 'plan', 'timeCreated']))
    elif command == 'show':
        cli.out(cli.call('mig-exec/get', id=a.id), _exec_print)
    elif command == 'bind':
        cli.out(cli.call('mig-exec/bind', id=a.id, binding=_binding_of(a) or {}, maxConcurrency=a.max_concurrency), _exec_print)
    elif command == 'run':
        if a.detach:
            cli.out(cli.call('mig-exec/run', id=a.id, isDetached=True, untilAction=a.until_action, actionLimit=a.action_limit))
            return 0
        from dmt.mig.mig_exec import MigExec
        from dmt.run.engine import signal_install
        scope = {key: value for key, value in (('untilStep', a.until_action), ('stepLimit', a.action_limit)) if value is not None}
        result = MigExec(cli.ctx.project, a.id).run(scope, on_event=None if a.json else _progress_printer(), signal_handler=signal_install)
        cli.out(result, lambda d: print(f'run {d["runId"]} ended: {d["reason"]}' + (f'\n{d["error"]}' if d.get('error') else '')))
        return 0 if result['reason'] in ('completed', 'paused', 'stopped', 'scope') else 2
    elif command == 'pause':
        cli.out(cli.call('mig-exec/pause', id=a.id))
    elif command == 'exit':
        cli.out(cli.call('mig-exec/exit', id=a.id, note=a.note), _exec_print)
    elif command == 'done':
        cli.out(cli.call('mig-exec/manual/done', id=a.id, action=a.action), _exec_print)
    elif command == 'report':
        cli.out(cli.call('mig-exec/report', id=a.id), lambda d: (print(f'{d["state"]} {d["reason"]}: {d["count"]}'),
                                                               _print_table(d['tableList'], ['key', 'source', 'target', 'created', 'same', 'conflict', 'failed'])))
    elif command == 'export':
        cli.out(cli.call('mig-exec/export', id=a.id, isPlan=a.plan, isExec=a.exec, path=a.out), lambda d: print(f'written {d["path"]} ({d["size"]} bytes, {d["container"]})'))
    elif command == 'outcome':
        data = cli.call('mig-exec/outcome/list', id=a.id, action=a.action, outcome=a.outcome)
        cli.out(data, lambda d: _print_table([{**one, 'detail': one.get('reason') or json.dumps(one.get('diff') or '', ensure_ascii=False)[:120]}
                                              for one in d['outcomeList']], ['action', 'id', 'outcome', 'detail']))
    elif command == 'log':
        since = a.since
        while True:
            data = cli.call('mig-exec/event/list', id=a.id, since=since)
            for event in data['eventList']:
                print(json.dumps(event, ensure_ascii=False))
            since = data['next']
            if not a.follow:
                break
            time.sleep(1)
    return 0


def _receipt_print(receipt: dict) -> None:
    print(f'{receipt["action"]["name"]}: {receipt["state"]}, {"clean" if receipt["isClean"] else "not clean"}' + (f' ({receipt["summary"]})' if receipt.get('summary') else ''))
    for key in ('different', 'missing', 'ambiguous', 'failed'):
        for one in (receipt.get('sampleList') or {}).get(key) or []:
            detail = one.get('reason') or one.get('key') or '; '.join(f'{diff["column"]}: {diff.get("expected", diff.get("source"))} / {diff.get("target")}' for diff in one.get('diff') or [])
            print(f'  {key:<10} {one["id"]}  {detail}')


def _check_plan_print(plan: dict) -> None:
    version = plan.get('version') or {}
    print(f'{plan["name"]} ({plan["id"]}), version {version.get("number")} of {version.get("count")}' + (' with changes not saved' if version.get('isDirty') else '')
          + f': {"can run" if plan.get("isRunnable") else "cannot run yet"}')
    _print_table([{**one, 'what': one.get('database') or one.get('plan'), 'through': one.get('throughName') or ''} for one in plan['paramList']], ['id', 'type', 'what', 'name', 'through'])
    def side_text(one: dict, side: str) -> str:
        said = (one.get('tableBySide') or {}).get(side) or {}
        return f'{said.get("param") or "?"}.{said.get("logical") or said.get("id") or "?"} v{said.get("version") or "?"}' + (' (gone)' if said.get('isMissing') else '')
    _print_table([{'id': one['id'], 'kind': one['kind'], 'source': side_text(one, 'source'), 'target': side_text(one, 'target'),
                   'rules': (one.get('column') or {}).get('from') or '', 'columns': len((one.get('resolved') or {}).get('columnList') or []), 'problems': len(one.get('problemList') or [])}
                  for one in plan['actionList']], ['id', 'kind', 'source', 'target', 'rules', 'columns', 'problems'])
    for one in plan.get('problemList') or []:
        if not one.get('abnormal'):
            print(f'{one["level"]:<8} {one["where"]}: {one["message"]}')
    for one in plan.get('dependList') or []:
        print(f'{"not as expected":<16} {one["kind"]} ({one["effect"]} left out): {one["message"]}' + (f' [{len(one["actionList"])} actions]' if one.get('actionList') else ''))


def _check_exec_print(one: dict) -> None:
    count = one.get('count') or {}
    progress = one.get('progress') or {}
    print(f'{one["name"]} ({one["id"]}): {one["state"]}' + (f' ({one["reason"]}: {one["detail"]})' if one.get('reason') else '')
          + f' · {progress.get("batchDone", 0)}/{progress.get("batchTotal", 0)} batches · ' + ', '.join(f'{count.get(key, 0)} {key}' for key in ('checked', 'same', 'different', 'missing', 'ambiguous', 'failed')))
    if one.get('actionList'):
        _print_table([{'action': item['name'], 'state': item['state'], 'batches': f'{item["batchDone"]}/{item["batchTotal"]}', 'clean': item['isClean'], 'summary': item.get('summary') or item.get('error') or ''}
                      for item in one['actionList']], ['action', 'state', 'batches', 'clean', 'summary'])


def _check_report_print(one: dict, is_log: bool = False) -> None:
    print(f'{one["name"]} ({one["key"]}): {one.get("state")}' + (f' ({one["reason"]})' if one.get('reason') else '') + (', clean' if one.get('isClean') else '')
          + f' · written {one.get("time")}' + (' · with the plan' if one.get('hasPlan') else '') + (' · with the execution' if one.get('hasExec') else ''))
    for receipt in one.get('actionList') or []:
        _receipt_print(receipt)
    if one.get('runList'):
        _print_table([{'run': run['index'], 'started': run.get('timeStart'), 'ended': run.get('timeEnd') or '', 'how': run.get('reason') or 'going', 'host': run.get('host') or ''}
                      for run in one['runList']], ['run', 'started', 'ended', 'how', 'host'])
    for error in one.get('errorList') or []:
        print(f'{error.get("level"):<8}{error.get("time") or "":<28}{error.get("where")}: {str(error.get("message") or "").splitlines()[0] if error.get("message") else ""}')
    if is_log:
        for line in one.get('logList') or []:
            print(f'{line.get("time") or "":<28}{line.get("level"):<8}{line.get("text")}')


def _check_command(cli: Cli, group: str, command: str) -> int:
    a = cli.args
    if group == 'check-report':
        if command == 'list':
            cli.out(cli.call('check/report/list'), lambda d: _print_table([{**one, 'with': ', '.join(word for word, has in (('plan', one['hasPlan']), ('execution', one['hasExec'])) if has)}
                                                                          for one in d['reportList']], ['key', 'name', 'state', 'isClean', 'time', 'with', 'partition']))
        elif command == 'show':
            cli.out(cli.call('check/report/get', key=a.key), lambda d: _check_report_print(d, a.log))
        return 0
    if group == 'check-plan':
        if command == 'list':
            cli.out(cli.call('check/plan/list'), lambda d: _print_table(d['planList'], ['id', 'name', 'partition', 'actionCount', 'choiceMapCount']))
        elif command == 'create':
            cli.out(cli.call('check/plan/create', name=a.name, migPlan=a.mig_plan), _check_plan_print)
        elif command == 'show':
            cli.out(cli.call('check/plan/get', id=a.id), _check_plan_print)
        elif command == 'remove':
            cli.call('check/plan/remove', id=a.id)
            cli.done()
        elif command == 'param':
            param = {key: value for key, value in (('id', a.param), ('database', a.database), ('connection', a.connection), ('pool', a.pool), ('plan', a.mig_plan)) if value}
            param['type'] = 'mig-plan' if a.mig_plan else 'database'
            cli.out(cli.call('check/plan/param/set', id=a.id, param=param), _check_plan_print)
        elif command == 'add':
            side = {}
            for key, text in (('source', a.source), ('target', a.target)):
                if '.' not in text:
                    raise CliError(f'the {key} is written param.table, as {key}.new_area')
                side[key] = dict(zip(('param', 'table'), text.split('.', 1)))
            cli.out(cli.call('check/plan/action/add', id=a.id, add={'kind': a.kind, **side}), _check_plan_print)
        elif command == 'try':
            cli.out(cli.call('check/plan/action/run', id=a.id, action=a.action, rowMax=a.rows), lambda d: _receipt_print(d['receipt']))
        elif command == 'save':
            cli.out(cli.call('check/plan/save', id=a.id, isNewVersion=a.new, note=a.note), _check_plan_print)
        elif command == 'discard':
            cli.out(cli.call('check/plan/discard', id=a.id), _check_plan_print)
        elif command == 'versions':
            cli.out(cli.call('check/plan/version/list', id=a.id), lambda d: _print_table(d['versionList'], ['number', 'versionId', 'time', 'isHead', 'isLocked', 'note']))
        elif command == 'checkout':
            cli.out(cli.call('check/plan/version/checkout', id=a.id, version=a.version, isDiscarded=a.discard), _check_plan_print)
        elif command == 'localize':
            cli.out(cli.call('check/plan/localize', id=a.id, param=a.param), _check_plan_print)
        elif command == 'tables':
            cli.out(cli.call('check/plan/table/list', id=a.id), lambda d: _print_table([{**one, 'in': one['param'], 'versions': len(one['versionList']), 'actions': len(one['actionList']),
                                                                                          'state': (one.get('state') or {}).get('state'), 'from': (one.get('from') or {}).get('kind')}
                                                                                         for one in d['tableList']], ['id', 'logical', 'name', 'in', 'version', 'versions', 'actions', 'from', 'state']))
        elif command == 'table-copy':
            if '.' not in a.table:
                raise CliError('the table is written param.table, as target.new_area')
            param, table = a.table.split('.', 1)
            cli.out(cli.call('check/plan/table/add', id=a.id, param=a.into or param, copyFrom={'param': param, 'table': table}, logical=a.logical),
                    lambda d: print(f'copied as the table {d["id"]} ({d["logical"]}) assumed to be in {d["param"]}'))
        elif command == 'table-version':
            cli.out(cli.call('check/plan/table/version/add', id=a.id, table=a.table, note=a.note, isRead=a.read, isMoved=a.move),
                    lambda d: print(f'{d["logical"]}: version {d["version"]} of {len(d["versionList"])}' + (f' · {d["difference"]["text"]}' if (d.get('difference') or {}).get('text') else '')))
        return 0
    if command == 'create':
        cli.out(cli.call('check/exec/create', plan=a.plan, name=a.name), lambda d: print(f'made the check execution {d["id"]} in {d["dir"]}'))
    elif command == 'derive':
        listed = lambda text: [one.strip() for one in text.split(',') if one.strip()] or None  # noqa: E731
        param = {'id': a.id, 'outcomeList': listed(a.outcome), 'actionList': listed(a.action)}
        if a.preview:
            cli.out(cli.call('check/exec/derive', isPreview=True, **param), lambda d: (
                print(f'derived from {d["execName"]} ({d["state"]}): {d["rowCount"]} {", ".join(d["outcomeList"])} rows by {d["actionCount"]} actions'),
                _print_table([{'action': one['name'], 'kind': one['kind'], 'rows': one['rowCount'] if one['kind'] == 'row-compare' else 'counted again', 'checked again': one['isIncluded'], 'why not': one['why']}
                              for one in d['actionList']], ['action', 'kind', 'rows', 'checked again', 'why not'])))
        else:
            cli.out(cli.call('check/exec/derive', name=a.name, **param),
                    lambda d: print(f'made the check execution {d["id"]} ({d["name"]}), derived from {d["derivedFrom"]["execName"]}: {d["derivedFrom"]["rowCount"]} rows by {d["derivedFrom"]["actionCount"]} actions, in {d["dir"]}'))
    elif command == 'list':
        cli.out(cli.call('check/exec/list'), lambda d: _print_table([{**one, 'plan': f'{(one.get("from") or {}).get("planName")} v{(one.get("from") or {}).get("versionNumber")}', 'clean': one.get('isClean'),
                                                                      'batches': f'{(one.get("progress") or {}).get("batchDone", 0)}/{(one.get("progress") or {}).get("batchTotal", 0)}'} for one in d['execList']],
                                                                    ['id', 'name', 'state', 'batches', 'clean', 'plan', 'timeCreated']))
    elif command == 'show':
        cli.out(cli.call('check/exec/get', id=a.id), _check_exec_print)
    elif command == 'run':
        if a.detach:
            cli.out(cli.call('check/exec/run', id=a.id, isDetached=True))
            return 0
        from dmt.check.check_exec import CheckExec
        from dmt.run.engine import signal_install
        result = CheckExec(cli.ctx.project, a.id).run(on_event=None if a.json else _progress_printer(), signal_handler=signal_install)
        cli.out(result, lambda d: print(f'run {d["runId"]} ended: {d["reason"]}' + (f'\n{d["error"]}' if d.get('error') else '')))
        return 0 if result['reason'] in ('completed', 'paused', 'stopped') else 2
    elif command == 'pause':
        cli.out(cli.call('check/exec/pause', id=a.id))
    elif command == 'report':
        cli.out(cli.call('check/exec/report', id=a.id), lambda d: (print(f'{d["exec"]["name"]}: {d["state"]}, {"clean" if d["isClean"] else "not clean"} ({d["actionCleanCount"]} of {d["actionCount"]} actions clean)'),
                                                                  [_receipt_print(receipt) for receipt in d['actionList']]))
    elif command == 'export':
        param = {'id': a.id, 'isPlan': a.plan, 'isExec': a.exec, 'container': a.container or ('zip' if a.exec and not a.out else None)}
        if a.out:
            param['path'] = os.path.abspath(a.out)
        data = cli.call('check/exec/export', **param)
        if not a.out:
            data['path'] = cli.ctx.project.path('export', 'resource', data['exportId'] + ('.zip' if data['container'] == 'zip' else '.yaml'))
        cli.out(data, lambda d: print(f'{d["path"]} ({d["state"]}' + (', with the plan' if d['isPlan'] else '') + (f', with the execution: {d["fileCount"]} files' if d['isExec'] else '') + ')'))
    elif command == 'outcome':
        data = cli.call('check/exec/outcome/list', id=a.id, action=a.action, outcome=a.outcome, batch=a.batch)
        cli.out(data, lambda d: _print_table([{**one, 'detail': one.get('reason') or one.get('key') or json.dumps(one.get('diff') or '', ensure_ascii=False)[:160]} for one in d['outcomeList']],
                                             ['batch', 'id', 'outcome', 'detail']))
    elif command == 'remove':
        cli.call('check/exec/remove', id=a.id)
        cli.done()
    return 0


def _local_command(cli: Cli, command: str) -> int:
    a = cli.args
    if command == 'create':
        from dmt.local.store import LocalDataverse
        from dmt.schema.database_object import DatabaseObject
        schema = DatabaseObject(cli.ctx.project, a.from_database).reading_active()['schema']
        LocalDataverse.create(os.path.abspath(a.dir), schema)
        cli.out({'dir': os.path.abspath(a.dir), 'tableCount': len(schema['tableList'])},
                lambda d: print(f'a local database of {d["tableCount"]} tables in {d["dir"]}'))
        return 0
    if command == 'serve':
        from dmt.local.mock_webapi import MockServer
        from dmt.local.store import LocalDataverse
        option = {'token': a.token, 'throttleEvery': a.throttle_every, 'failRate': a.fail_rate, 'latencyMs': a.latency_ms}
        server = MockServer(LocalDataverse(os.path.abspath(a.dir)), port=a.port, option=option)
        print(json.dumps({'event': 'ready', 'url': server.url}), flush=True)
        try:
            server.server.serve_forever()
        except KeyboardInterrupt:
            pass
        return 0
    return 1


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.group:
        parser.print_help()
        return 1
    try:
        return run_command(Cli(args))
    except CliError as error:
        # --json: the failure in the shape of every answer, on the output a program reads
        if args.json:
            print(json.dumps({'code': error.code, 'message': str(error), 'data': error.data}, ensure_ascii=False, indent=1))
        else:
            print(f'dmt: {error}', file=sys.stderr)
        return 1
