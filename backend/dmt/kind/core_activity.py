"""The executions of a kind of the core kept as the requests of Activity sent to it (doc/dmt_core_resource.md#an-execution):
a connection tested, a pool tested, a database scanned. Each request with its reply is one execution, in the shape
every kind answers (dmt.execution/1); nothing is stored for it: the log of Activity is what keeps them
(dmt/core/message.py), and clearing the log removes them.

    activity_execution_list(project, resource, path, item_of?, label_of?)   the executions of a resource, the newest first
        item_of(request, reply) -> the ids of the items of the resource a run gave (a scan: the scan result)
        label_of(request) -> how a person names what was done (a scan: its own name); else the title of the request
    activity_made_by(project, path, item_of)   { item id: the id of the latest execution that gave it }
"""
from __future__ import annotations

from typing import Callable, List, Optional

from dmt.kind.kind_resource import item_ref_of
from dmt.kind.kind_store import EXECUTION_FORMAT, STATE_DONE, STATE_FAILED, STATE_RUNNING

KEPT_BY = 'activity'


def _thread_list(project, path: str, limit: int) -> List[tuple]:
    """the requests sent to a resource itself, each with its reply (None: never answered), oldest first"""
    from dmt.core.message import MessageStore
    message_list = [one for one in MessageStore(project).list(target=path, limit=limit) if str(one.get('target') or '') == path]
    reply_by = {one.get('replyTo'): one for one in message_list if one.get('role') == 'reply' and one.get('replyTo')}
    return [(one, reply_by.get(one['id'])) for one in message_list if one.get('role') == 'request']


def activity_made_by(project, path: str, item_of: Callable, limit: int = 2000) -> dict:
    out = {}
    for request, reply in _thread_list(project, path, limit):
        if reply and reply.get('status') != 'error':
            for item_id in item_of(request, reply) or []:
                out[item_id] = request['id']
    return out


def activity_execution_list(project, resource, path: str, item_of: Optional[Callable] = None, label_of: Optional[Callable] = None, limit: int = 2000) -> List[dict]:
    out: List[dict] = []
    for request, reply in _thread_list(project, path, limit):
        state_list = [{'state': STATE_RUNNING, 'time': request.get('time') or ''}]
        if reply:
            is_failed = reply.get('status') == 'error'
            why = next((str(block.get('text') or '') for block in reply.get('content') or [] if isinstance(block, dict) and block.get('type') == 'text'), '') if is_failed else ''
            state_list.append({'state': STATE_FAILED if is_failed else STATE_DONE, 'time': reply.get('time') or '', **({'error': why or str(reply.get('title') or '')} if is_failed else {})})
        output_list = []
        if reply and reply.get('status') != 'error' and item_of:
            for item_id in item_of(request, reply) or []:
                record = resource.item_find(item_id)
                if record:
                    output_list.append({'name': 'result', 'ref': item_ref_of(resource.ref, record)})
        out.append({'format': EXECUTION_FORMAT, 'id': request['id'], 'action': str(request.get('kind') or ''), 'label': str((label_of(request) if label_of else '') or request.get('title') or request.get('kind') or ''),
                    'keptBy': KEPT_BY, 'stateList': state_list, 'param': request.get('param') or {}, 'inputList': [], 'outputList': output_list,
                    **({'summary': {'title': reply.get('title') or ''}} if reply and reply.get('title') else {})})
    return sorted(out, key=lambda one: (one['stateList'][0]['time'], one['id']), reverse=True)
