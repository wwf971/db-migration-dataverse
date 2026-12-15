"""A plugin run by the main program of another language (doc/dmt_core_resource.md#either-main-program-runs-any-plugin):
the host of a plugin, a child process answering for the one instance of that plugin in a workspace, and what the
main program holds of it.

    python -m dmt.kind.kind_host --workspace {folder} --kind {plugin id}

The protocol is the stdio transport's (doc/dmt_impl_api.md#transports): a JSON object a line in, { id, name, param };
one a line out, { id, answer }, the answer { code, message, data }. The first line out says it is there:
{ "event": "ready", "kind": id }.

    name                  param                                             data
    describe                                                                the kind as declared, what of it has code here
    item/list             { type? }                                         { itemList }
    item/get, item/read   { item }                                          { item }, { data }
    item/hold             { type, data, name, origin }                      { item }: held as it is given (the main
                                                                            program checked it: a file loaded)
    item/remove           { item }                                          { removed }
    item/rename           { item, name }                                    { item }
    action/run            { action, param, inputList: [{ name, ref, record, data }] }
                                                                            { execution }, or { answer } when not recorded
    execution/list, /get, /remove    { execution }                          { executionList }, { execution }, { removed }
    export/run            { export, item: { ref, record, data }, param, inputList }
                                                                            { fileName, mediaType, base64, record, summary? }
    export/record/list                                                      { recordList }

**The main program hands over what the plugin takes** (inputList, item: each with its reference, its record and its
data), resolved from whatever holds it; the host keeps the folder of its instance itself and **never asks back**.

    host_serve(workspace, kind id)      the loop of the child
    HostedResource                      the resource of a plugin the main program holds through its host: the same
                                        questions as any resource, each carried to the child
    hosted_kind_set()                   the plugins this program is told to run through a host though it has their
                                        code (DMT_KIND_HOSTED: ids between commas; the tests, and a check of the protocol)
"""
from __future__ import annotations

import argparse
import atexit
import base64
import json
import os
import subprocess
import sys
import threading
from typing import Any, Dict, List, Optional

from dmt.core.error import DmtError, external, invalid, not_found
from dmt.kind.kind_resource import Resource

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


# ---------- the child: answering for one instance

def _handed_take(declared_list: List[dict], handed_list: Optional[List[dict]], what: str):
    """what was handed over, by the names an action or an export declares: (taken, said)"""
    taken: Dict[str, Any] = {}
    said: List[dict] = []
    name_by = {put['name']: put for put in declared_list}
    for one in handed_list or []:
        put = name_by.get(str(one.get('name') or ''))
        if not put:
            raise invalid(f'{what} takes no {one.get("name")}: it takes {", ".join(name_by) or "nothing"}')
        each = {'ref': one.get('ref') or {}, 'record': one.get('record') or {}, 'data': one.get('data')}
        if put['isMany']:
            taken.setdefault(put['name'], []).append(each)
        else:
            taken[put['name']] = each
        said.append({'name': put['name'], 'ref': each['ref']})
    for put in declared_list:
        if put['name'] not in taken and not put['isOptional']:
            raise invalid(f'{what} needs {put["label"]}: {put["type"]}')
    return taken, said


def _host_answer(resource: Resource, name: str, param: dict) -> Any:
    from dmt.kind.kind_declare import kind_set, param_checked
    kinds = kind_set()
    if name == 'describe':
        return {'kind': kinds.describe(resource.kind), 'actionList': [action['id'] for action in resource.kind['actionList'] if hasattr(resource, 'action_' + action['id'].replace('-', '_'))],
                'exportList': [export['id'] for export in resource.kind['exportList'] if hasattr(resource, 'export_' + export['id'].replace('-', '_'))]}
    if name == 'item/list':
        return {'itemList': resource.item_list(param.get('type'))}
    if name == 'item/get':
        return {'item': resource.item_find(str(param.get('item') or ''))}
    if name == 'item/read':
        return {'data': resource.item_read(str(param.get('item') or ''))}
    if name == 'item/of-before':
        return {'data': resource.item_of_before(str(param.get('type') or ''), param.get('data'), param.get('said') or {})}
    if name == 'item/hold':
        return {'item': resource.item_hold(str(param.get('type') or ''), param.get('data'), str(param.get('name') or ''), param.get('origin') or {'by': 'person'})}
    if name == 'item/remove':
        return {'removed': resource.item_remove(str(param.get('item') or ''))['id']}
    if name == 'item/rename':
        return {'item': resource.item_rename(str(param.get('item') or ''), str(param.get('name') or ''))}
    if name == 'action/run':
        action = kinds.action_of(resource.kind, str(param.get('action') or ''))
        what = f'{action["label"]} of {resource.kind["label"]}'
        taken, said = _handed_take(action['inputList'], param.get('inputList'), what)
        answer = resource.action_run_taken(action, param_checked(action['paramSchema'], param.get('param'), what), taken, said)
        return answer if 'answer' in answer and 'stateList' not in answer else {'execution': answer}
    if name == 'execution/list':
        return {'executionList': resource.execution_list()}
    if name == 'execution/get':
        return {'execution': resource.execution_find(str(param.get('execution') or ''))}
    if name == 'execution/remove':
        return {'removed': resource.execution_remove(str(param.get('execution') or ''))['id']}
    if name == 'export/run':
        export = kinds.export_of(resource.kind, str(param.get('export') or ''))
        what = f'{export["label"]} of {resource.kind["label"]}'
        handed = param.get('item') or {}
        item = {'ref': handed.get('ref') or {}, 'record': handed.get('record') or {}, 'data': handed.get('data')}
        taken, said = _handed_take(export['inputList'], param.get('inputList'), what)
        answer = resource.export_run_taken(export, param_checked(export['paramSchema'], param.get('param'), what), item, taken, said)
        return {**{key: value for key, value in answer.items() if key != 'data'}, 'base64': base64.b64encode(answer['data']).decode('ascii')}
    if name == 'export/record/list':
        return {'recordList': resource.export_record_list()}
    raise not_found(f'the host of a plugin answers no {name}')


def host_serve(workspace: str, kind_id: str, stream_in=None, stream_out=None) -> None:
    from dmt.core.project import Project
    from dmt.kind.kind_declare import kind_set
    from dmt.kind.kind_resource import resource_class_of
    stream_in = stream_in or sys.stdin
    stream_out = stream_out or sys.stdout

    def say(value: dict) -> None:
        stream_out.write(json.dumps(value, ensure_ascii=False) + '\n')
        stream_out.flush()

    kind = kind_set().get(kind_id)
    cls = resource_class_of(kind)
    if not cls:
        say({'event': 'failed', 'kind': kind_id, 'message': f'{kind["label"]} has no code in python'})
        return
    say({'event': 'ready', 'kind': kind_id})
    for line in stream_in:
        line = line.strip()
        if not line:
            continue
        call_id = None
        try:
            call = json.loads(line)
            call_id = call.get('id')
            # the workspace as it is now: the main program may have written since the call before
            resource = cls(Project(workspace), kind_id)
            answer = {'code': 0, 'message': '', 'data': _host_answer(resource, str(call.get('name') or ''), call.get('param') or {})}
        except DmtError as error:
            answer = {'code': error.code, 'message': error.message, 'data': error.data}
        except Exception as error:  # noqa: BLE001
            answer = {'code': -1, 'message': f'{type(error).__name__}: {error}', 'data': None}
        say({'id': call_id, 'answer': answer})


# ---------- the main program: a plugin held through its host

class _Host:
    """the child process of one plugin in one workspace, kept while it is used"""

    def __init__(self, workspace: str, kind: dict):
        self.workspace, self.kind = workspace, kind
        self.lock = threading.Lock()
        self.process: Optional[subprocess.Popen] = None
        self.count = 0

    def command(self) -> List[str]:
        said = (self.kind.get('implement') or {})
        for language, how in said.items():
            if language != 'python' and how.get('host'):
                # a plugin of another language: its own executable, the same arguments
                host = how['host'] if os.path.isabs(str(how['host'])) else os.path.join(self.kind['dir'], str(how['host']))
                return [host, '--workspace', self.workspace, '--kind', self.kind['id']]
        return [sys.executable, '-m', 'dmt.kind.kind_host', '--workspace', self.workspace, '--kind', self.kind['id']]

    def _start(self) -> None:
        env = {**os.environ, 'PYTHONUTF8': '1', 'PYTHONPATH': os.pathsep.join([BACKEND_DIR, *filter(None, [os.environ.get('PYTHONPATH')])])}
        # the child is the plugin itself: it never runs its own plugin through a host of its own
        env.pop('DMT_KIND_HOSTED', None)
        self.process = subprocess.Popen(self.command(), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env, cwd=BACKEND_DIR, text=True, encoding='utf-8', bufsize=1)
        first = self.process.stdout.readline()
        try:
            said = json.loads(first) if first.strip() else {}
        except ValueError:
            said = {}
        if said.get('event') != 'ready':
            self.stop()
            raise external(f'the host of {self.kind["label"]} did not start: {said.get("message") or first.strip() or "it said nothing"}')

    def stop(self) -> None:
        process, self.process = self.process, None
        if process:
            try:
                process.stdin.close()
            except Exception:  # noqa: BLE001
                pass
            try:
                process.wait(timeout=3)
            except Exception:  # noqa: BLE001
                process.kill()
            try:
                process.stdout.close()
            except Exception:  # noqa: BLE001
                pass

    def call(self, name: str, param: Optional[dict] = None) -> Any:
        with self.lock:
            for attempt in (1, 2):
                if self.process is None or self.process.poll() is not None:
                    self._start()
                self.count += 1
                call_id = f'{self.count}'
                try:
                    self.process.stdin.write(json.dumps({'id': call_id, 'name': name, 'param': param or {}}, ensure_ascii=False) + '\n')
                    self.process.stdin.flush()
                    while True:
                        line = self.process.stdout.readline()
                        if not line:
                            raise BrokenPipeError('the host ended')
                        try:
                            said = json.loads(line)
                        except ValueError:
                            continue
                        if said.get('id') == call_id and 'answer' in said:
                            answer = said['answer']
                            break
                except (BrokenPipeError, OSError):
                    # a host that ended is started again once: what it kept is in its folder
                    self.stop()
                    if attempt == 2:
                        raise external(f'the host of {self.kind["label"]} does not answer')
                    continue
                if answer.get('code') != 0:
                    raise DmtError(int(answer.get('code') or -1), str(answer.get('message') or ''), answer.get('data'))
                return answer.get('data')


_host_by_key: Dict[tuple, _Host] = {}
_host_lock = threading.Lock()


def _host_of(workspace: str, kind: dict) -> _Host:
    with _host_lock:
        key = (os.path.realpath(workspace), kind['id'])
        if key not in _host_by_key:
            _host_by_key[key] = _Host(workspace, kind)
        return _host_by_key[key]


def host_stop_all() -> None:
    with _host_lock:
        for host in _host_by_key.values():
            host.stop()
        _host_by_key.clear()


atexit.register(host_stop_all)


def hosted_kind_set() -> set:
    return {one.strip() for one in (os.environ.get('DMT_KIND_HOSTED') or '').split(',') if one.strip()}


def kind_is_hosted(kind: dict) -> bool:
    """whether the plugin is run through a host here: it has no code in python and names a host of another
    language, or this program was told to (DMT_KIND_HOSTED)"""
    if not kind.get('isPlugin'):
        return False
    if kind['id'] in hosted_kind_set():
        return True
    said = kind.get('implement') or {}
    return 'python' not in said and any(how.get('host') for how in said.values())


class HostedResource(Resource):
    """The instance of a plugin held through its host: what it holds and does is asked of the child, which keeps the
    folder of the instance; what it takes is resolved here, by the main program, and handed over"""

    def __init__(self, project, resource_id: str = ''):
        super().__init__(project, resource_id or self.kind_id)
        if self.id != self.kind_id:
            raise not_found(f'{self.kind["label"]} has one instance a workspace: {self.kind_id}')
        self.host = _host_of(project.root, self.kind)

    @classmethod
    def resource_list(cls, project, kind: dict) -> List[dict]:
        return [{'kind': kind['id'], 'id': kind['id'], 'name': kind['label']}]

    @property
    def name(self) -> str:
        return self.kind['label']

    def item_list(self, type_ref: Optional[str] = None) -> List[dict]:
        return self.host.call('item/list', {'type': type_ref})['itemList']

    def item_find(self, item_id: str) -> Optional[dict]:
        return self.host.call('item/get', {'item': item_id})['item']

    def item_read(self, item_id: str, version: str = '') -> Any:
        return self.host.call('item/read', {'item': item_id})['data']

    def item_of_before(self, type_ref: str, data: Any, said: dict) -> Any:
        return self.host.call('item/of-before', {'type': type_ref, 'data': data, 'said': said})['data']

    def item_hold(self, type_ref: str, data: Any, name: str, origin: dict) -> dict:
        return self.host.call('item/hold', {'type': type_ref, 'data': data, 'name': name, 'origin': origin})['item']

    def item_remove(self, item_id: str) -> dict:
        return {'id': self.host.call('item/remove', {'item': item_id})['removed']}

    def item_rename(self, item_id: str, name: str) -> dict:
        return self.host.call('item/rename', {'item': item_id, 'name': name})['item']

    @staticmethod
    def _handed_of(taken: dict) -> List[dict]:
        out = []
        for name, each in taken.items():
            for one in (each if isinstance(each, list) else [each]):
                out.append({'name': name, 'ref': one['ref'], 'record': one['record'], 'data': one['data']})
        return out

    def action_run_taken(self, action: dict, param: dict, taken: dict, said: List[dict]) -> dict:
        answer = self.host.call('action/run', {'action': action['id'], 'param': param, 'inputList': self._handed_of(taken)})
        return answer['execution'] if 'execution' in answer else answer

    def action_code_has(self, action_id: str) -> bool:
        return action_id in self.host.call('describe')['actionList']

    def export_code_has(self, export_id: str) -> bool:
        return export_id in self.host.call('describe')['exportList']

    def export_run_taken(self, export: dict, param: dict, item: dict, taken: dict, said: List[dict]) -> dict:
        answer = self.host.call('export/run', {'export': export['id'], 'param': param, 'item': {'ref': item['ref'], 'record': item['record'], 'data': item['data']},
                                               'inputList': self._handed_of(taken)})
        return {**{key: value for key, value in answer.items() if key != 'base64'}, 'data': base64.b64decode(answer['base64'])}

    def execution_list(self) -> List[dict]:
        return self.host.call('execution/list')['executionList']

    def execution_find(self, execution_id: str) -> Optional[dict]:
        return self.host.call('execution/get', {'execution': execution_id})['execution']

    def execution_remove(self, execution_id: str) -> dict:
        return {'id': self.host.call('execution/remove', {'execution': execution_id})['removed']}

    def export_record_list(self) -> List[dict]:
        return self.host.call('export/record/list')['recordList']


def hosted_class_of(kind: dict):
    """the class of a plugin held through its host: one a kind, since a class says the kind it is of"""
    return type(f'Hosted_{kind["id"].replace("-", "_")}', (HostedResource,), {'kind_id': kind['id']})


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='the host of a plugin: its instance in a workspace, asked over stdin and stdout')
    parser.add_argument('--workspace', required=True)
    parser.add_argument('--kind', required=True)
    option = parser.parse_args()
    host_serve(option.workspace, option.kind)
