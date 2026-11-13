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
    pass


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
            raise CliError(f'{api_name}: {answer["message"]}')
        return answer['data']

    def out(self, data: Any, human=None) -> None:
        if self.args.json or human is None:
            print(json.dumps(data, ensure_ascii=False, indent=1))
        else:
            human(data)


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
    parser = argparse.ArgumentParser(prog='dmt', description='db-migration-tool: migrate between two Dataverse databases from a migration schema kept in a react-doc doc page')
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

    p = sub.add_parser('example', help='a project of example data').add_subparsers(dest='command')
    one = p.add_parser('create')
    one.add_argument('dir')
    one.add_argument('--rows', type=int, default=300)
    one.add_argument('--webapi', action='store_true', help='reach the databases through the mock Web API (dmt local serve) instead of directly')

    p = sub.add_parser('database', help='databases').add_subparsers(dest='command')
    p.add_parser('list')
    one = p.add_parser('show')
    one.add_argument('id')
    one = p.add_parser('add')
    one.add_argument('id')
    one.add_argument('--name', default='')
    one.add_argument('--description', default='')
    one.add_argument('--side', default='', choices=['', 'source', 'target'])
    one.add_argument('--connection', default='')
    one.add_argument('--schema-db', default='')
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
    one = p.add_parser('run', help='a scan run now: scan-table-list, scan-choice-list, scan-all, scan-custom, scan-system, scan-intersect, scan-migration')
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

    p = sub.add_parser('schema', help='the migration schema').add_subparsers(dest='command')
    one = p.add_parser('show')
    one.add_argument('--category')
    p.add_parser('objects')
    one = p.add_parser('bind')
    one.add_argument('object')
    one.add_argument('--category', default='real')
    one = p.add_parser('create')
    one.add_argument('name')
    one.add_argument('--category', default='real')
    one = p.add_parser('items')
    one.add_argument('--category')
    one.add_argument('--kind')
    one = p.add_parser('check')
    one.add_argument('database')
    one.add_argument('--category')
    one = p.add_parser('import')
    one.add_argument('database')
    one.add_argument('table', nargs='+')
    one.add_argument('--category')
    one = p.add_parser('copy')
    one.add_argument('doc_page')
    one.add_argument('object')
    one.add_argument('--from-category', default='example')
    one.add_argument('--to-category', default='example')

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
    one = p.add_parser('main', help='the canvas the page of its database shows')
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
    p.add_parser('list', help='the queries kept, with their groups')
    one = p.add_parser('show', help='a query kept: its text and the FetchXML it becomes')
    one.add_argument('id')

    p = sub.add_parser('doc', help='the doc page of the project').add_subparsers(dest='command')
    p.add_parser('init')
    one = p.add_parser('serve', help='starts react-doc dev on it (in the background)')
    one.add_argument('--port', type=int)
    p.add_parser('status')
    p.add_parser('stop')

    p = sub.add_parser('plan', help='plans').add_subparsers(dest='command')
    one = p.add_parser('derive')
    one.add_argument('source')
    one.add_argument('target')
    one.add_argument('--category')
    one.add_argument('--name', default='')
    one.add_argument('--option', action='append', help='key=value: batchSize, extractPartitionCount, maxConcurrency ...')
    one.add_argument('--dry-run', action='store_true', help='derive and show, keep nothing')
    p.add_parser('list')
    one = p.add_parser('show')
    one.add_argument('id')
    one = p.add_parser('remove')
    one.add_argument('id')

    p = sub.add_parser('execution', help='executions of plans').add_subparsers(dest='command')
    one = p.add_parser('create')
    one.add_argument('plan')
    one.add_argument('--name', default='')
    one.add_argument('--max-concurrency', type=int)
    one.add_argument('--breakpoint', action='append', help='a step or a phase after which the run pauses')
    p.add_parser('list')
    one = p.add_parser('show')
    one.add_argument('id')
    one = p.add_parser('run', help='runs or resumes; ctrl-c pauses, twice stops')
    one.add_argument('id')
    one.add_argument('--until-step')
    one.add_argument('--until-phase')
    one.add_argument('--step-limit', type=int)
    one.add_argument('--breakpoint', action='append')
    one.add_argument('--detach', action='store_true', help='in a process of its own')
    for name in ('pause', 'stop', 'report', 'dlq'):
        one = p.add_parser(name)
        one.add_argument('id')
    one = p.add_parser('log')
    one.add_argument('id')
    one.add_argument('--since', type=int, default=0)
    one.add_argument('--follow', action='store_true')

    p = sub.add_parser('verification', help='verifications of executions').add_subparsers(dest='command')
    one = p.add_parser('create')
    one.add_argument('execution')
    one.add_argument('--name', default='')
    one.add_argument('--sample-rate', type=float)
    one = p.add_parser('list')
    one.add_argument('execution')
    for name in ('show', 'run', 'report', 'pause'):
        one = p.add_parser(name)
        one.add_argument('execution')
        one.add_argument('id')
        if name == 'run':
            one.add_argument('--detach', action='store_true')

    p = sub.add_parser('local', help='local databases: rehearsals, tests').add_subparsers(dest='command')
    one = p.add_parser('create', help='a local database whose schema is one database of the migration schema')
    one.add_argument('dir')
    one.add_argument('--from-schema', required=True, help='the db of the migration schema (legacy, cloud)')
    one.add_argument('--category')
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


def run_command(cli: Cli) -> int:
    a = cli.args
    group, command = a.group, getattr(a, 'command', None)
    if group == 'call':
        answer = api_call(a.name, json.loads(a.param), cli.ctx)
        print(json.dumps(answer, ensure_ascii=False, indent=1))
        return 0 if answer['code'] == 0 else 1
    if group == 'apis':
        data = cli.call('api/list')
        cli.out(data, lambda d: _print_table([{'name': one['name'], 'description': one['description']} for one in d['apiList']], ['name', 'description']))
        return 0
    if group == 'serve':
        from dmt.api.transport import http_serve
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
        data = cli.call('example/create', dir=a.dir, rowCount=a.rows, isWebApi=a.webapi)
        cli.out(data, lambda d: [print(line) for line in d.get('stepList', [])])
        return 0
    if group == 'database':
        if command == 'list':
            data = cli.call('database/list')
            cli.out(data, lambda d: _print_table([{**one, 'tables': (one.get('tableList') or {}).get('count', ''), 'read': one.get('timeRead') or ''} for one in d['databaseList']],
                                                 ['id', 'name', 'side', 'api', 'schemaDb', 'connection', 'tables', 'read']))
        elif command == 'show':
            cli.out(cli.call('database/get', id=a.id))
        elif command == 'add':
            cli.out(cli.call('database/create', id=a.id, name=a.name, description=a.description, side=a.side, connection=a.connection, schemaDb=a.schema_db))
        elif command == 'bind':
            cli.out(cli.call('database/bind', id=a.id, connection=a.connection))
        elif command == 'remove':
            cli.call('database/remove', id=a.id)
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
    if group == 'rename':
        cli.out(cli.call('resource/rename', path=a.path, name=a.name))
        return 0
    if group == 'schema':
        if command == 'show':
            cli.out(cli.call('schema/get', category=a.category))
        elif command == 'objects':
            data = cli.call('schema/object/list')
            cli.out(data, lambda d: _print_table(d['objectList'], ['id', 'name', 'type']))
        elif command == 'bind':
            cli.out(cli.call('schema/bind', object=a.object, category=a.category))
        elif command == 'create':
            cli.out(cli.call('schema/create', name=a.name, category=a.category))
        elif command == 'items':
            data = cli.call('schema/item/list', category=a.category, kind=a.kind)
            cli.out(data, lambda d: _print_table(d['itemList'], ['kind', 'key', 'name', 'path']))
        elif command == 'check':
            data = cli.call('schema/check', database=a.database, category=a.category)
            cli.out(data, lambda d: (_print_table(d['problemList'], ['level', 'table', 'column', 'message']),
                                     print(f'{d["errorCount"]} errors, {len(d["problemList"]) - d["errorCount"]} warnings, {d["tableCount"]} tables checked')))
        elif command == 'import':
            cli.out(cli.call('schema/import', database=a.database, tableList=a.table, category=a.category))
        elif command == 'copy':
            cli.out(cli.call('schema/copy', fromDocPage=a.doc_page, fromObject=a.object, fromCategory=a.from_category, toCategory=a.to_category))
        return 0
    if group == 'canvas':
        if command == 'list':
            cli.out(cli.call('canvas/list', database=a.database), lambda d: _print_table(d['canvasList'], ['database', 'id', 'name', 'origin', 'tableCount', 'time']))
        elif command == 'show':
            data = cli.call('canvas/get', database=a.database, id=a.id)
            cli.out(data, lambda d: (_print_table(d['tableList'], ['logical', 'name', 'columnCount', 'timeRead', 'isInSchema']),
                                     print('looked up, not on the canvas: ' + (', '.join(one['logical'] for one in d['externalList']) or 'nothing'))))
        elif command == 'create':
            cli.out(cli.call('canvas/create', database=a.database, name=a.name, tableList=a.table))
        elif command in ('add', 'take'):
            data = cli.call('canvas/table/add' if command == 'add' else 'canvas/table/remove', database=a.database, id=a.id, tableList=a.table)
            cli.out(data, lambda d: _print_table(d['tableList'], ['logical', 'name', 'columnCount', 'timeRead', 'isInSchema']))
        elif command == 'refresh':
            data = cli.call('canvas/refresh', database=a.database, id=a.id)
            cli.out(data, lambda d: print(f'{d["canvas"]["name"]}: {d["canvas"]["tableCount"]} tables read {d["canvas"]["time"]}; changed: {(d["changeList"] or [{}])[0].get("count", 0)}'))
        elif command == 'main':
            cli.out(cli.call('canvas/main/set', database=a.database, id=a.id))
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
    if group == 'plan':
        if command == 'derive':
            data = cli.call('plan/derive', source=a.source, target=a.target, category=a.category, name=a.name,
                            option=_option_parse(a.option) or None, isSaved=not a.dry_run)
            cli.out(data, _plan_print)
        elif command == 'list':
            data = cli.call('plan/list')
            cli.out(data, lambda d: _print_table([{**one, 'executable': one['isExecutable'], 'problem': ' '.join(f'{k} {v}' for k, v in one['problemCount'].items() if v)}
                                                  for one in d['planList']], ['id', 'name', 'timeCreated', 'tableCount', 'stepCount', 'executable', 'problem']))
        elif command == 'show':
            cli.out(cli.call('plan/get', id=a.id), _plan_print)
        elif command == 'remove':
            cli.call('plan/remove', id=a.id)
        return 0
    if group == 'execution':
        return _execution_command(cli, command)
    if group == 'verification':
        return _verification_command(cli, command)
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
    plan, summary = data['plan'], data['summary']
    print(f'plan {summary.get("id") or "(not kept)"}: {summary["name"]}  executable: {summary["isExecutable"]}')
    print('tables, in the order of loading:')
    _print_table([{'rank': t['rank'], 'table': t['pair'], 'match': t['match'], 'write': t['write'], 'columns': len(t['columnList']),
                   'abandoned': len(t['abandonList'])} for t in plan['tableList']], ['rank', 'table', 'match', 'write', 'columns', 'abandoned'])
    print('phases:')
    for phase in plan['phaseList']:
        print(f'  {phase["id"]}: ' + ', '.join(step['id'] for step in phase['stepList']))
    problem = plan['problemList']
    if problem:
        print('problems:')
        _print_table(problem, ['level', 'where', 'message'])


def _execution_print(data: dict) -> None:
    print(f'execution {data["id"]}: {data.get("name")}  status: {data["status"]}  plan {data["plan"].get("id")}')
    for phase in data.get('phaseList') or []:
        print(f'  {phase["id"]}')
        for step in phase['stepList']:
            stat = ', '.join(f'{k} {v}' for k, v in (step.get('stat') or {}).items() if not isinstance(v, (dict, list)))
            print(f'    {step["status"]:<8} {step["id"]:<52} {step["taskDone"]}/{step["taskTotal"]} tasks  {stat}' + (f'  ERROR {step["error"]}' if step.get('error') else ''))


def _execution_command(cli: Cli, command: str) -> int:
    a = cli.args
    if command == 'create':
        option = {}
        if a.max_concurrency:
            option['maxConcurrency'] = a.max_concurrency
        if a.breakpoint:
            option['breakpointList'] = a.breakpoint
        data = cli.call('execution/create', plan=a.plan, name=a.name, option=option or None)
        cli.out(data, lambda d: print(f'created the execution {d["id"]} in {d["dir"]}'))
    elif command == 'list':
        data = cli.call('execution/list')
        cli.out(data, lambda d: _print_table([{**one, 'progress': f'{(one.get("progress") or {}).get("stepDone", "?")}/{(one.get("progress") or {}).get("stepTotal", "?")}',
                                               'plan': (one.get('plan') or {}).get('id')} for one in d['executionList']],
                                             ['id', 'name', 'status', 'progress', 'plan', 'timeCreated']))
    elif command == 'show':
        cli.out(cli.call('execution/get', id=a.id), _execution_print)
    elif command == 'run':
        scope = {'untilStep': a.until_step, 'untilPhase': a.until_phase, 'stepLimit': a.step_limit, 'breakpointList': a.breakpoint}
        if a.detach:
            cli.out(cli.call('execution/run', id=a.id, isDetached=True, **scope))
            return 0
        from dmt.execution.execution import Execution
        from dmt.execution.runner import execution_run
        from dmt.run.engine import signal_install
        execution = Execution(cli.ctx.project, a.id)
        result = execution_run(execution, {k: v for k, v in scope.items() if v}, on_event=None if a.json else _progress_printer(), signal_handler=signal_install)
        cli.out(result, lambda d: print(f'run {d["runId"]} ended: {d["reason"]}' + (f'\n{d["error"]}' if d.get('error') else '')))
        return 0 if result['reason'] in ('completed', 'paused', 'scope', 'breakpoint') else 2
    elif command in ('pause', 'stop'):
        cli.out(cli.call(f'execution/{command}', id=a.id))
    elif command == 'report':
        cli.out(cli.call('execution/report', id=a.id), lambda d: (print(f'status {d["status"]}: {d["stat"]}'),
                                                                   _print_table(d['tableList'], ['label', 'status', 'rowCount', 'success', 'dlq'])))
    elif command == 'dlq':
        data = cli.call('execution/dlq', id=a.id)
        cli.out(data, lambda d: _print_table(d['dlqList'], ['stepId', 'batch', 'sourceId', 'error']))
    elif command == 'log':
        since = a.since
        while True:
            data = cli.call('execution/event/list', id=a.id, since=since)
            for event in data['eventList']:
                print(json.dumps(event, ensure_ascii=False))
            since = data['next']
            if not a.follow:
                break
            time.sleep(1)
    return 0


def _verification_command(cli: Cli, command: str) -> int:
    a = cli.args
    if command == 'create':
        option = {'sampleRate': a.sample_rate} if a.sample_rate else None
        data = cli.call('verification/create', execution=a.execution, name=a.name, option=option)
        cli.out(data, lambda d: print(f'created the verification {d["id"]} in {d["dir"]}'))
    elif command == 'list':
        data = cli.call('verification/list', execution=a.execution)
        cli.out(data, lambda d: _print_table(d['verificationList'], ['id', 'name', 'status', 'timeCreated']))
    elif command == 'show':
        cli.out(cli.call('verification/get', execution=a.execution, id=a.id))
    elif command == 'pause':
        cli.out(cli.call('verification/pause', execution=a.execution, id=a.id))
    elif command == 'run':
        if a.detach:
            cli.out(cli.call('verification/run', execution=a.execution, id=a.id, isDetached=True))
            return 0
        from dmt.execution.execution import Execution
        from dmt.run.engine import signal_install
        from dmt.verification.verification import Verification
        verification = Verification(Execution(cli.ctx.project, a.execution), a.id)
        result = verification.run(on_event=None if a.json else _progress_printer(), signal_handler=signal_install)
        cli.out(result, lambda d: print(f'run {d["runId"]} ended: {d["reason"]}'))
    elif command == 'report':
        data = cli.call('verification/report', execution=a.execution, id=a.id)
        cli.out(data, lambda d: (print(f'status {d["status"]}: {d["stat"]}'), _print_table(d['checkList'], ['check', 'table', 'result']),
                                 _print_table(d['exceptionList'][:30], ['check', 'table', 'key', 'reason'])))
    return 0


def _local_command(cli: Cli, command: str) -> int:
    a = cli.args
    if command == 'create':
        from dmt.local.store import LocalDataverse
        from dmt.plan.derive import schema_model_read
        from dmt.schema.schema_check import schema_of_model
        _, model = schema_model_read(cli.ctx.project, a.category)
        schema = schema_of_model(model, a.from_schema)
        LocalDataverse.create(os.path.abspath(a.dir), schema)
        print(f'a local database of {len(schema["tableList"])} tables in {os.path.abspath(a.dir)}')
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
        print(f'dmt: {error}', file=sys.stderr)
        return 1
