"""The one api every kind of resource answers (doc/dmt_core_resource.md#one-api): the kinds, the resources, their
items (listed, read, found by type, loaded from a file or copied from another resource, written as a file, removed), their actions and executions,
their special exports. What only a kind has stays in the apis of its own."""
from __future__ import annotations

import base64
import hashlib
import json
import os
from typing import Any, Optional

from dmt.api.registry import api
from dmt.core.error import invalid, not_found
from dmt.kind.kind_declare import kind_set
from dmt.kind.kind_find import copy_type_of, input_resolve, item_find, origin_state, ref_state
from dmt.kind.kind_resource import item_ref_of, resource_class_of, resource_list, resource_open
from dmt.kind.kind_store import execution_state_of
from dmt.util.fileio import bytes_write_atomic, yaml_parse
from dmt.util.ids import time_now

ITEM_FILE_FORMAT = 'dmt.item-file/1'


def _kind_said(kind: dict) -> dict:
    kinds = kind_set()
    try:
        has_code = bool(resource_class_of(kind))
        why = '' if has_code else 'it has no code in python'
    except Exception as error:  # noqa: BLE001
        has_code, why = False, f'its code does not load: {type(error).__name__}: {error}'
    from dmt.kind.kind_host import kind_is_hosted
    return {**kinds.describe(kind), 'languageList': sorted(kind.get('implement') or {}) or (['python'] if has_code else []), 'isRunnable': has_code,
            **({'isHosted': True} if kind_is_hosted(kind) else {}), **({'why': why} if why else {})}


def _execution_said(project, resource, record: dict) -> dict:
    """an execution as it is read: its state now, and each thing it took and gave held against what is there"""
    def held(one: dict) -> dict:
        found = ref_state(project, one.get('ref'))
        return {**one, 'state': found['state'], **({'why': found['why']} if found.get('why') else {}), **({'nameNow': found['name']} if found.get('name') else {})}
    return {**record, **{key: value for key, value in execution_state_of(record).items() if key in ('state', 'error')}, 'time': (record.get('stateList') or [{}])[0].get('time'),
            'inputList': [held(one) for one in record.get('inputList') or []], 'outputList': [held(one) for one in record.get('outputList') or []]}


def _item_said(project, resource, record: dict) -> dict:
    return {**record, 'ref': item_ref_of(resource.ref, record), **origin_state(project, resource, record)}


@api('kind/list', 'the kinds of resource this program has, each as declared: the items it holds, its actions, its slots, its special exports, whether it has code here', is_project=False)
def api_kind_list(ctx):
    kinds = kind_set()
    return {'kindList': [_kind_said(kind) for kind in kinds.list()], 'problemList': kinds.problems()}



@api('resource/list', 'the resources there are, of a kind or of every kind: [{ kind, id, name }]')
def api_resource_list(ctx, kind: Optional[str] = None):
    return {'resourceList': resource_list(ctx.project, kind)}


@api('item/list', 'the items a resource holds, of a type or of every type, each with its record and whether what it came from is still there')
def api_item_list(ctx, resource: dict, type: Optional[str] = None):
    opened = resource_open(ctx.project, resource)
    return {'resource': opened.ref, 'itemList': [_item_said(ctx.project, opened, record) for record in opened.item_list(type)]}


@api('item/get', 'one item of a resource: its record, how it came to be held against what is there')
def api_item_get(ctx, resource: dict, item: str):
    opened = resource_open(ctx.project, resource)
    return {'resource': opened.ref, 'item': _item_said(ctx.project, opened, opened.item_get(item))}


@api('item/read', 'the data of an item, or of a part of it (a place: /schema)')
def api_item_read(ctx, resource: dict, item: str, part: Optional[str] = None):
    opened = resource_open(ctx.project, resource)
    record = opened.item_get(item)
    data = opened.item_read(item)
    if part:
        from type_system import place_value_list
        found = place_value_list(data, part)
        if len(found) != 1:
            raise not_found(f'{record.get("name") or item} holds nothing at {part}')
        data = found[0]['value']
    return {'ref': item_ref_of(opened.ref, record, part or ''), 'data': data}


@api('item/find', 'every item of the workspace that is of a type, or serves for it (an older version it reads, a part of a larger item, a narrowed type), whoever holds it')
def api_item_find(ctx, type: str):
    return {'type': type, 'itemList': item_find(ctx.project, type)}


def _file_read(file: Optional[str], text: Optional[str], name: Optional[str]):
    if file:
        path = os.path.abspath(os.path.expanduser(file))
        if not os.path.isfile(path):
            raise not_found(f'no file {file}')
        with open(path, 'rb') as handle:
            raw = handle.read()
        name = name or os.path.basename(path)
    elif text is not None:
        raw = text.encode('utf-8')
    else:
        raise invalid('a file is named by its path (file), or given as its text (text, with name)')
    try:
        said = raw.decode('utf-8')
        value = json.loads(said) if said.lstrip().startswith('{') else yaml_parse(said)
    except (UnicodeDecodeError, ValueError, Exception) as error:  # noqa: BLE001
        raise invalid(f'{name or "the file"} does not read: {error}')
    return value, {'name': name or 'a file', 'hash': hashlib.sha256(raw).hexdigest(), 'time': time_now()}


@api('item/load', 'an item loaded from a file into a resource: the file of an item (dmt.item-file/1), or its data alone saying its format. Held, saying the file; removed whenever asked')
def api_item_load(ctx, resource: dict, file: Optional[str] = None, text: Optional[str] = None, name: Optional[str] = None, type: Optional[str] = None):
    opened = resource_open(ctx.project, resource)
    value, said = _file_read(file, text, name)
    item_name = ''
    if isinstance(value, dict) and value.get('format') == ITEM_FILE_FORMAT:
        item = value.get('item') or {}
        type = type or item.get('type')
        item_name = str(item.get('name') or '')
        if isinstance(value.get('heldBy'), dict):
            # who held it when the file was written, as the file says: said, never followed
            said['heldBy'] = {key: value['heldBy'].get(key) for key in ('kind', 'id', 'name') if value['heldBy'].get(key)}
        value = value.get('data')
    kinds = kind_set()
    if not type:
        # the type the data says, or the one type of the kind it is given where asked
        said_type = kinds.types.type_of(value)
        candidate = [hold['type'] for hold in opened.kind['holdList'] if hold['isLoadable'] and said_type and kinds.types.given_where_asked(said_type, hold['type'])['how'] not in ('no', 'part')]
        if not candidate:
            raise invalid(f'{said["name"]} holds {said_type or "data saying no format"}: {opened.kind["label"]} loads {", ".join(hold["type"] for hold in opened.kind["holdList"] if hold["isLoadable"]) or "nothing"}')
        # the narrowest that holds: a type narrowed from another says more of the item
        type = next((one for one in candidate if kinds.types.get(one).get('narrows') and not kinds.types.check(value, one)), candidate[0])
    record = opened.item_load(type, value, item_name or os.path.splitext(said['name'])[0], said)
    return {'resource': opened.ref, 'item': _item_said(ctx.project, opened, record)}


@api('item/copy', 'an item another resource holds copied into a resource (localized): held there, saying what it was copied from, and kept when that is removed; a resource keeps a copy of what it loads from a file. item: its reference (a part, a version); type: what it is held as, when it serves for more than one; name: else its own')
def api_item_copy(ctx, resource: dict, item: dict, type: Optional[str] = None, name: Optional[str] = None):
    opened = resource_open(ctx.project, resource)
    type = type or copy_type_of(ctx.project, opened.kind, item)
    taken = input_resolve(ctx.project, item, type)
    record = opened.item_copy(type, taken['data'], name or str(taken['record'].get('name') or ''), taken['ref'])
    return {'resource': opened.ref, 'item': _item_said(ctx.project, opened, record)}


@api('item/file', 'an item written as a file, to be loaded again as the same item: its record and its data (dmt.item-file/1). to: where it is written; without it, answered as text')
def api_item_file(ctx, resource: dict, item: str, to: Optional[str] = None):
    opened = resource_open(ctx.project, resource)
    record = opened.item_get(item)
    value = {'format': ITEM_FILE_FORMAT, 'written': {'time': time_now(), 'by': 'db-migration-tool'},
             'item': {key: record.get(key) for key in ('id', 'type', 'name', 'time', 'origin') if record.get(key) is not None},
             'heldBy': opened.ref, 'data': opened.item_read(item)}
    text = json.dumps(value, ensure_ascii=False)
    file_name = f'{(record.get("name") or record["id"]).replace("/", "-")}.json'
    if to:
        path = os.path.abspath(os.path.expanduser(to))
        bytes_write_atomic(path, text.encode('utf-8'))
        return {'fileName': os.path.basename(path), 'path': path, 'size': len(text.encode('utf-8'))}
    return {'fileName': file_name, 'text': text}


@api('item/remove', 'an item removed from a resource: what was loaded from a file, what an action gave and is no longer wanted. What was made from it stays, saying it is gone')
def api_item_remove(ctx, resource: dict, item: str):
    opened = resource_open(ctx.project, resource)
    return {'removed': opened.item_remove(item)['id']}


@api('item/rename', 'the name of an item of a resource')
def api_item_rename(ctx, resource: dict, item: str, name: str):
    opened = resource_open(ctx.project, resource)
    return {'item': _item_said(ctx.project, opened, opened.item_rename(item, name))}


@api('action/list', 'the actions of a resource, each with what it takes and gives')
def api_action_list(ctx, resource: dict):
    opened = resource_open(ctx.project, resource)
    return {'resource': opened.ref, 'actionList': opened.kind['actionList']}


@api('action/run', 'an action of a resource run: input { name: reference of an item }, param its parameters. Answers its execution; an action not recorded answers { answer }')
def api_action_run(ctx, resource: dict, action: str, param: Optional[dict] = None, input: Optional[dict] = None):
    opened = resource_open(ctx.project, resource)
    answer = opened.action_run(action, param, input)
    if 'answer' in answer and 'stateList' not in answer:
        return answer
    return {'resource': opened.ref, 'execution': _execution_said(ctx.project, opened, answer)}


@api('execution/list', 'the executions a resource keeps, the newest first, each with what it took and gave held against what is there')
def api_execution_list(ctx, resource: dict):
    opened = resource_open(ctx.project, resource)
    return {'resource': opened.ref, 'executionList': [_execution_said(ctx.project, opened, record) for record in opened.execution_list()]}


@api('execution/get', 'one execution of a resource')
def api_execution_get(ctx, resource: dict, execution: str):
    opened = resource_open(ctx.project, resource)
    return {'resource': opened.ref, 'execution': _execution_said(ctx.project, opened, opened.execution_get(execution))}


@api('execution/remove', 'an execution removed: the items it gave stay, and say their origin is gone')
def api_execution_remove(ctx, resource: dict, execution: str):
    opened = resource_open(ctx.project, resource)
    return {'removed': opened.execution_remove(execution)['id']}


@api('export/list', 'the special exports there are, of every kind or for a type: what each is an export of, what it writes, who writes it')
def api_export_list(ctx, type: Optional[str] = None):
    kinds = kind_set()
    out = []
    for kind in kinds.list():
        for export in kind['exportList']:
            if not type or kinds.types.given_where_asked(type, export['of'])['how'] != 'no':
                out.append({**export, 'kind': kind['id'], 'kindLabel': kind['label'], 'isRunnable': bool(resource_class_of(kind))})
    return {'exportList': out}


@api('export/run', 'a special export written: of an item (its reference), by the resource whose kind declares it; input: what else it is told as items ({ name: reference }: a scope to narrow by). to: the file it is written into; without it, answered as base64. Never held: a record of it is kept')
def api_export_run(ctx, resource: dict, export: str, item: dict, param: Optional[dict] = None, input: Optional[dict] = None, to: Optional[str] = None):
    opened = resource_open(ctx.project, resource)
    answer = opened.export_run(export, item, param, input)
    out = {'fileName': answer['fileName'], 'mediaType': answer['mediaType'], 'size': len(answer['data']), 'record': answer['record'], **({'summary': answer['summary']} if answer.get('summary') else {})}
    if to:
        path = os.path.abspath(os.path.expanduser(to))
        if os.path.isdir(path):
            path = os.path.join(path, answer['fileName'])
        bytes_write_atomic(path, answer['data'])
        return {**out, 'path': path}
    return {**out, 'base64': base64.b64encode(answer['data']).decode('ascii')}


@api('export/record/list', 'what a resource wrote as special exports before: the item each was of, its parameters, when, the name of its file')
def api_export_record_list(ctx, resource: dict):
    opened = resource_open(ctx.project, resource)
    def held(record: dict) -> dict:
        found = ref_state(ctx.project, record.get('item'))
        return {**record, 'state': found['state'], **({'why': found['why']} if found.get('why') else {})}
    return {'resource': opened.ref, 'recordList': [held(record) for record in opened.export_record_list()]}
