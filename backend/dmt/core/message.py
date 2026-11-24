"""The messages of a project (doc/dmt_impl_message.md): one log of what was asked of the tool and
what it answered, kept for good, so what happened can always be looked at again.

Something done on a resource (a connection tested) is a message sent to it, a request; what came
of it is another message replying to the first. Both are lines of message/message.jsonl, appended
and never rewritten.

    message   { id, time, role, kind, target, thread, replyTo?, status?, title, content, elapsedMs? }
      role      request | reply | note
      kind      what it is about, dotted: connection.test
      target    the path of the resource it is sent to (dmt/core/graph.py): /connection/{id}
      thread    the id of the request a conversation starts with (its own id, for a request)
      status    of a reply or a note: ok | error | info. A request has none: its thread is pending
                until a reply stands under it
      title     a few words, for a list
      content   a list of blocks, free in what they hold; a client draws the types it knows:
                  { type: text, text, tone? }
                  { type: fields, itemList: [{ label, value }] }
                  { type: table, columnList: [{ key, title }], rowList: [{…}] }
                  { type: code, text }
                  { type: component, name, data }   drawn by a component of the client of that
                                                    name; data is all it needs, so a client
                                                    without it can still list what data holds

An action is registered by its kind (message_action): a function of (project, target, param)
answering { status?, title?, content }, or raising. message_send writes the request, runs the
action, writes the reply, whatever became of it.
"""
from __future__ import annotations

import json
import os
import threading
import time
from typing import Callable, Dict, List, Optional

from dmt.core.error import DmtError, invalid, not_found
from dmt.core.project import Project
from dmt.util.ids import id_new, time_now

FOLDER_MESSAGE = 'message'
ROLE_LIST = ['request', 'reply', 'note']
STATUS_LIST = ['ok', 'error', 'info']

_lock = threading.Lock()


class MessageAction:
    def __init__(self, kind: str, title: str, fn: Callable, target_kind: str, param_logged: Optional[Callable] = None):
        self.kind = kind
        self.title = title
        self.fn = fn
        self.target_kind = target_kind
        self.param_logged = param_logged


ACTION_BY_KIND: Dict[str, MessageAction] = {}


def message_action(kind: str, title: str, target_kind: str = '', param_logged: Optional[Callable] = None):
    """registers fn(project, target, param) -> { status?, title?, content } as what a request of this
    kind does. target_kind: the kind of resource it is sent to (the first segment of its path);
    param_logged(param) -> param: what the log keeps of what a request was sent, when that is large (the
    pictures of an export said by their count, not kept); the action itself is given all of it"""
    def wrap(fn):
        ACTION_BY_KIND[kind] = MessageAction(kind, title, fn, target_kind, param_logged)
        return fn
    return wrap


class MessageStore:
    def __init__(self, project: Project):
        self.project = project
        self.file = project.path(FOLDER_MESSAGE, 'message.jsonl')

    def append(self, message: dict) -> dict:
        record = {'id': id_new(), 'time': time_now(), **message}
        record.setdefault('thread', record['id'])
        record.setdefault('content', [])
        with _lock:
            os.makedirs(os.path.dirname(self.file), exist_ok=True)
            with open(self.file, 'a', encoding='utf-8') as f:
                f.write(json.dumps(record, ensure_ascii=False) + '\n')
        return record

    def list(self, target: Optional[str] = None, thread: Optional[str] = None, limit: int = 300) -> List[dict]:
        """the latest messages, oldest first: all, those sent to a resource (with what it holds: its
        path and the paths under it), or those of one thread"""
        if not os.path.isfile(self.file):
            return []
        out = []
        with open(self.file, 'r', encoding='utf-8') as f:
            for line in f:
                try:
                    message = json.loads(line)
                except ValueError:
                    continue  # a line cut by a process that died: the log goes on after it
                if thread and message.get('thread') != thread:
                    continue
                path = str(message.get('target') or '')
                if target and not (path == target or path.startswith(target.rstrip('/') + '/')):
                    continue
                out.append(message)
        return out[-max(1, int(limit)):]

    def stat(self) -> dict:
        """how much the log holds: { count, byteCount, file }"""
        if not os.path.isfile(self.file):
            return {'count': 0, 'byteCount': 0, 'file': os.path.relpath(self.file, self.project.root)}
        with open(self.file, 'rb') as f:
            count = sum(1 for line in f if line.strip())
        return {'count': count, 'byteCount': os.path.getsize(self.file), 'file': os.path.relpath(self.file, self.project.root)}

    def clear(self, keep: int = 0) -> dict:
        """the log emptied, to give its room back: every message, or all but the latest `keep`. What
        is removed is gone for good. Answers { removed, count, byteCount }"""
        keep = max(0, int(keep))
        with _lock:
            if not os.path.isfile(self.file):
                return {'removed': 0, **self.stat()}
            with open(self.file, 'r', encoding='utf-8') as f:
                line_list = [line for line in f if line.strip()]
            kept_list = line_list[-keep:] if keep else []
            temp = self.file + '.tmp'
            with open(temp, 'w', encoding='utf-8') as f:
                f.writelines(kept_list)
            os.replace(temp, self.file)
        return {'removed': len(line_list) - len(kept_list), **self.stat()}


def message_send(project: Project, kind: str, target: str, param: Optional[dict] = None) -> dict:
    """a request sent to a resource, done, and answered: { request, reply }"""
    action = ACTION_BY_KIND.get(kind)
    if not action:
        raise not_found(f'no action {kind}: {sorted(ACTION_BY_KIND)}')
    target = '/' + '/'.join(part for part in str(target or '').split('/') if part)
    if action.target_kind and target.split('/')[1:2] != [action.target_kind]:
        raise invalid(f'{kind} is sent to a {action.target_kind} (/{action.target_kind}/…), not to {target}')
    store = MessageStore(project)
    logged = action.param_logged(param or {}) if action.param_logged else param or {}
    request = store.append({'role': 'request', 'kind': kind, 'target': target, 'title': action.title, 'param': logged})
    start = time.monotonic()
    try:
        answer = action.fn(project, target, param or {}) or {}
        reply = {'status': answer.get('status') or 'ok', 'title': answer.get('title') or 'Done', 'content': answer.get('content') or []}
    except DmtError as error:
        reply = {'status': 'error', 'title': 'Failed', 'content': [{'type': 'text', 'text': error.message, 'tone': 'error'}]}
    except Exception as error:  # an action must never leave its request unanswered
        reply = {'status': 'error', 'title': 'Failed', 'content': [{'type': 'text', 'text': f'{type(error).__name__}: {error}', 'tone': 'error'}]}
    reply = store.append({'role': 'reply', 'kind': kind, 'target': target, 'thread': request['id'], 'replyTo': request['id'],
                          'elapsedMs': int((time.monotonic() - start) * 1000), **reply})
    return {'request': request, 'reply': reply}


def message_note(project: Project, target: str, title: str, content: Optional[list] = None, status: str = 'info', kind: str = 'note', thread: Optional[str] = None) -> dict:
    """something worth keeping that nobody asked for (or said under a thread)"""
    if status not in STATUS_LIST:
        raise invalid(f'the status of a message is one of {STATUS_LIST}')
    message = {'role': 'note', 'kind': kind, 'target': target or '/', 'status': status, 'title': title, 'content': content or []}
    if thread:
        message.update({'thread': thread, 'replyTo': thread})
    return MessageStore(project).append(message)


# ---------- the actions

@message_action('connection.test', 'Test the connection', 'connection')
def _connection_test(project: Project, target: str, param: dict) -> dict:
    """who the connection is (WhoAmI) and the version of the database"""
    from dmt.core.error import external
    from dmt.driver.base import DriverError
    from dmt.driver.registry import driver_of_connection
    rid = target.split('/')[2]
    driver = driver_of_connection(project, rid)
    start = time.monotonic()
    try:
        who = driver.who_am_i()
    except DriverError as error:
        raise external(error.message)
    finally:
        driver.close()
    return {'title': 'The connection answers', 'content': [{'type': 'component', 'name': 'connection-identity', 'data': {**who, 'elapsedMs': int((time.monotonic() - start) * 1000)}}]}


@message_action('pool.test', 'Test every connection of the pool', 'pool')
def _pool_test(project: Project, target: str, param: dict) -> dict:
    """WhoAmI through each connection of the pool, side by side: which accounts answer, as whom"""
    from concurrent.futures import ThreadPoolExecutor
    from dmt.core.resource import ConnectionStore, PoolStore
    from dmt.driver.base import DriverError
    from dmt.driver.registry import driver_of_connection
    pool = PoolStore(project).get(target.split('/')[2])
    connections = ConnectionStore(project)

    def one(connection_id: str) -> dict:
        record = connections.get(connection_id)
        row = {'id': connection_id, 'name': record.get('name'), 'user': (record.get('auth') or {}).get('user') or ''}
        start = time.monotonic()
        try:
            driver = driver_of_connection(project, connection_id)
            try:
                who = driver.who_am_i()
            finally:
                driver.close()
            # a local database has no accounts: everything answers as its one user
            row.update({'status': 'ok', 'userId': None if who.get('method') == 'local' else who.get('userId'), 'url': who.get('url')})
        except (DriverError, DmtError) as error:
            row.update({'status': 'error', 'error': error.message})
        row['elapsedMs'] = int((time.monotonic() - start) * 1000)
        return row

    with ThreadPoolExecutor(max_workers=min(16, max(1, len(pool['connectionList'])))) as executor:
        row_list = list(executor.map(one, pool['connectionList']))
    failed = [row for row in row_list if row['status'] != 'ok']
    # every account must be an account of its own: two connections answering as one user share its limits
    user_count: dict = {}
    for row in row_list:
        if row.get('userId'):
            user_count[row['userId']] = user_count.get(row['userId'], 0) + 1
    shared = sum(1 for row in row_list if user_count.get(row.get('userId'), 0) > 1)
    title = f'{len(row_list) - len(failed)} of {len(row_list)} connections answer'
    return {'status': 'error' if failed else 'ok', 'title': title,
            'content': [{'type': 'component', 'name': 'pool-test', 'data': {'rowList': row_list, 'sharedCount': shared}}]}


@message_action('database.scan', 'Scan the database', 'database')
def _database_scan(project: Project, target: str, param: dict) -> dict:
    """a scan of a database (doc/dmt_impl_schema.md#scans): param { action, param? }. The names of its tables or
    its option sets (param: the parameters of that scan), or tables read into the canvas of the scan"""
    from dmt.schema.database_object import KIND_CANVAS, SCAN_ACTION_BY_ID, DatabaseObject, choice_scan_tag
    action = SCAN_ACTION_BY_ID.get(str(param.get('action') or ''))
    if not action:
        raise invalid(f'a scan is one of {sorted(SCAN_ACTION_BY_ID)}')
    database_id = target.split('/')[2]
    out = DatabaseObject(project, database_id).scan_run(action['id'], param=param.get('param'))
    item_list = [{'label': 'Action', 'value': action['label']}]
    if out.get('param'):
        chosen = next((one['label'] for one in action.get('paramChoiceList') or [] if one['param'] == out['param']), '')
        item_list.append({'label': 'Parameters', 'value': f'{chosen} ({choice_scan_tag(out["param"])})'})
    content = [{'type': 'fields', 'itemList': item_list}]
    if out['kind'] == KIND_CANVAS:
        canvas = out['canvas']
        change = (canvas.get('changeList') or [None])[0]
        item_list += [{'label': 'Tables read', 'value': out['count']}, {'label': 'Option sets', 'value': len(canvas['schema'].get('choiceList') or [])},
                      {'label': 'Canvas', 'value': canvas['name']}]
        if change and change.get('time') == canvas.get('time'):
            item_list.append({'label': 'Changed since the last scan', 'value': change.get('count', 0)})
        content.append({'type': 'component', 'name': 'resource-link', 'data': {'path': f'/database/{database_id}/canvas/{canvas["id"]}'}})
        return {'title': f'{out["count"]} tables read', 'content': content}
    change = (out.get('nameList') or {}).get('change') or {}
    item_list.append({'label': 'Listed', 'value': out['count']})
    if change.get('added') or change.get('removed'):
        item_list += [{'label': 'New since the last list', 'value': ', '.join(change['added'][:20]) or 'none'}, {'label': 'Gone since the last list', 'value': ', '.join(change['removed'][:20]) or 'none'}]
    if out.get('canvas'):
        content.append({'type': 'component', 'name': 'resource-link', 'data': {'path': f'/database/{database_id}/canvas/{out["canvas"]["id"]}'}})
    return {'title': f'{out["count"]} listed', 'content': content}


@message_action('database.order', 'Plan the migration order of the tables', 'database')
def _database_order(project: Project, target: str, param: dict) -> dict:
    """the migration order of the tables of a database (doc/dmt_core_database.md#the-migration-order-of-tables):
    param { canvas?, version?, scope?, name? }. Computed from what was read (a scan result, or the active
    reading), of every table or of those of a table scope; nothing is read from the database"""
    from dmt.schema.mig_table_order import TableOrderStore, table_order_path
    database_id = target.split('/')[2]
    one = TableOrderStore(project, database_id).run(str(param.get('canvas') or ''), str(param.get('version') or ''), param.get('scope'), str(param.get('name') or ''))
    count = one['result']['count']
    source = one['from']
    item_list = [{'label': 'Computed from', 'value': source.get('name') if source.get('kind') == 'canvas' else 'the active reading'},
                 {'label': 'Scope', 'value': (one.get('scope') or {}).get('text') or (one.get('scope') or {}).get('name') or 'every table read'},
                 {'label': 'Tables', 'value': count['table']}, {'label': 'Levels', 'value': count['level']},
                 {'label': 'Cycles', 'value': f'{count["cycle"]} ({count["cycleTable"]} tables)' if count['cycle'] else 'none'},
                 {'label': 'Tables looking themselves up', 'value': count['self']}, {'label': 'Lookups deferred', 'value': count['deferred']}]
    content = [{'type': 'fields', 'itemList': item_list}]
    for text in one.get('warningList') or []:
        content.append({'type': 'text', 'text': text, 'tone': 'warning'})
    content.append({'type': 'component', 'name': 'resource-link', 'data': {'path': table_order_path(database_id, one['id'])}})
    def said(number: int, word: str) -> str:
        return f'{number} {word}' + ('' if number == 1 else 's')
    title = f'{said(count["table"], "table")} in {said(count["level"], "level")}' + (f', {said(count["cycle"], "cycle")}' if count['cycle'] else '')
    return {'status': 'ok', 'title': title, 'content': content}
