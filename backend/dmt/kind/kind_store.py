"""The files of an instance of a plugin (doc/dmt_core_resource.md#a-plugin): the folder is everything it keeps, in
the formats of the framework, so a plugin with code in two languages keeps the same folder from either.

    {workspace}/plugin/{instance}/
      plugin-instance.yaml         { format: dmt.plugin-instance/2, id, plugin, version, name, timeCreated }
      item/{id}/item.yaml          the record of an item (dmt.item/1): its type, its name, how it came to be
      item/{id}/data.json|.txt|.bin   its data, by the form of its type
      execution/{id}.yaml          an execution (dmt.execution/1)
      export/{id}.yaml             the record of a special export (dmt.export-record/1)

    InstanceFolder(dir)            the instance: there once something was written
    ItemFolder(dir, types)         its items: put, find, get, list, data_of, rename, remove
    ExecutionFolder(dir)           its executions: begin, state_add, finish, find, list, remove
    ExportFolder(dir)              the records of its special exports: add, list

The same folders serve anything keeping items, executions and export records as files of its own.
An id is given by the tool; a state is its history (stateList: the latest is the state now).
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
from typing import Any, Dict, List, Optional

from dmt.core.error import invalid, not_found
from dmt.util.fileio import bytes_write_atomic, dir_make, text_write_atomic, yaml_read, yaml_write_atomic
from dmt.util.ids import id_new, slug_check, time_now

INSTANCE_FOLDER = 'plugin'
INSTANCE_FILE = 'plugin-instance.yaml'
INSTANCE_FORMAT = 'dmt.plugin-instance/2'
ITEM_FORMAT = 'dmt.item/1'
EXECUTION_FORMAT = 'dmt.execution/1'
EXPORT_FORMAT = 'dmt.export-record/1'
ORIGIN_BY_LIST = ['execution', 'file', 'person', 'copy', 'before']
STATE_RUNNING, STATE_DONE, STATE_FAILED, STATE_CANCELLED, STATE_INTERRUPTED = 'running', 'done', 'failed', 'cancelled', 'interrupted'
STATE_LIST = [STATE_RUNNING, STATE_DONE, STATE_FAILED, STATE_CANCELLED, STATE_INTERRUPTED]
DATA_FILE_BY_FORM = {'data': 'data.json', 'text': 'data.txt', 'bytes': 'data.bin'}


def write_guard() -> None:
    """one window writes at a time, as everything of a workspace (doc/dmt_impl_config.md#several-windows-on-one-data-folder)"""
    from dmt.schema.frontend_object_write import write_guard as guard
    guard()


def origin_checked(origin: Optional[dict]) -> dict:
    """how an item came to be, as its record says it (doc/dmt_core_resource.md#an-item)"""
    said = dict(origin or {'by': 'person'})
    if said.get('by') not in ORIGIN_BY_LIST:
        raise invalid(f'an item came to be by one of {", ".join(ORIGIN_BY_LIST)}')
    if said['by'] == 'execution' and not said.get('execution'):
        raise invalid('an item made by an execution says which')
    if said['by'] == 'file' and not isinstance(said.get('file'), dict):
        raise invalid('an item loaded from a file says the file: { name, hash, time }')
    if said['by'] == 'copy' and not isinstance(said.get('from'), dict):
        raise invalid('an item copied says what it was copied from')
    return said


def _id_file_list(folder: str, extension: str) -> List[str]:
    if not os.path.isdir(folder):
        return []
    return sorted(name[:-len(extension)] for name in os.listdir(folder) if name.endswith(extension) and not name.startswith('.'))


class InstanceFolder:
    def __init__(self, folder: str):
        self.dir = folder
        self.file = os.path.join(folder, INSTANCE_FILE)

    @property
    def is_written(self) -> bool:
        return os.path.isfile(self.file)

    def read(self) -> Optional[dict]:
        return yaml_read(self.file) if self.is_written else None

    def ensure(self, plugin: str, version: int, name: str) -> dict:
        found = self.read()
        if found:
            return found
        write_guard()
        dir_make(self.dir)
        data = {'format': INSTANCE_FORMAT, 'id': os.path.basename(self.dir), 'plugin': plugin, 'version': version, 'name': name, 'timeCreated': time_now()}
        yaml_write_atomic(self.file, data, header='An instance of a plugin (doc/dmt_core_resource.md#a-plugin): this folder is everything it keeps.\n'
                                                  'Written by the tool. Removing the folder removes the instance and nothing else.')
        return data

    def path(self, *part: str) -> str:
        return os.path.join(self.dir, *part)


class ItemFolder:
    def __init__(self, folder: str, types):
        self.dir = folder
        self.types = types

    def _item_dir(self, item_id: str) -> str:
        return os.path.join(self.dir, slug_check(item_id, 'the id of an item'))

    def id_list(self) -> List[str]:
        if not os.path.isdir(self.dir):
            return []
        return sorted(name for name in os.listdir(self.dir) if os.path.isfile(os.path.join(self.dir, name, 'item.yaml')))

    def find(self, item_id: str) -> Optional[dict]:
        path = os.path.join(self._item_dir(item_id), 'item.yaml')
        return yaml_read(path) if os.path.isfile(path) else None

    def get(self, item_id: str) -> dict:
        found = self.find(item_id)
        if not found:
            raise not_found(f'no item {item_id} here')
        return found

    def list(self, type_ref: Optional[str] = None) -> List[dict]:
        out = [self.find(item_id) for item_id in self.id_list()]
        out = [one for one in out if one and (not type_ref or one.get('type') == type_ref)]
        return sorted(out, key=lambda one: (one.get('time') or '', one['id']), reverse=True)

    def data_of(self, item_id: str) -> Any:
        record = self.get(item_id)
        path = os.path.join(self._item_dir(item_id), record['dataFile'])
        if not os.path.isfile(path):
            raise not_found(f'the data of {record.get("name") or item_id} is not there')
        if record['dataFile'].endswith('.json'):
            with open(path, encoding='utf-8') as file:
                return json.load(file)
        if record['dataFile'].endswith('.txt'):
            with open(path, encoding='utf-8') as file:
                return file.read()
        with open(path, 'rb') as file:
            return file.read()

    def put(self, type_ref: str, data: Any, name: str, origin: Optional[dict] = None, item_id: Optional[str] = None, extra: Optional[dict] = None) -> dict:
        """an item written: its data as the form of its type says, its record beside it. The data is held to its
        type by whoever calls (an output of an action is checked before it is held). extra: what else its record
        says (summary: a few figures of it, so a list of items reads no data)"""
        declared = self.types.get(type_ref)
        base = self.types.base_of(type_ref) if declared else None
        if not base:
            raise invalid(f'{type_ref} is not declared here: nothing of it is held')
        if base['form'] not in DATA_FILE_BY_FORM:
            raise invalid(f'an item of the form {base["form"]} is not held here yet')
        write_guard()
        item_id = item_id or id_new()
        folder = dir_make(self._item_dir(item_id))
        data_file = DATA_FILE_BY_FORM[base['form']]
        if base['form'] == 'data':
            raw = json.dumps(data, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
        elif base['form'] == 'text':
            raw = str(data).encode('utf-8')
        else:
            raw = bytes(data)
        bytes_write_atomic(os.path.join(folder, data_file), raw)
        record = {'format': ITEM_FORMAT, 'id': item_id, 'type': type_ref, 'name': str(name or ''), 'time': time_now(), 'origin': origin_checked(origin),
                  'hash': hashlib.sha256(raw).hexdigest(), 'size': len(raw), 'dataFile': data_file, **(extra or {})}
        yaml_write_atomic(os.path.join(folder, 'item.yaml'), record)
        return record

    def rename(self, item_id: str, name: str) -> dict:
        record = self.get(item_id)
        write_guard()
        record['name'] = str(name or '').strip()
        yaml_write_atomic(os.path.join(self._item_dir(item_id), 'item.yaml'), record)
        return record

    def remove(self, item_id: str) -> dict:
        record = self.get(item_id)
        write_guard()
        shutil.rmtree(self._item_dir(item_id))
        return record


class ExecutionFolder:
    def __init__(self, folder: str):
        self.dir = folder

    def _file(self, execution_id: str) -> str:
        return os.path.join(self.dir, f'{slug_check(execution_id, "the id of an execution")}.yaml')

    def find(self, execution_id: str) -> Optional[dict]:
        path = self._file(execution_id)
        return yaml_read(path) if os.path.isfile(path) else None

    def get(self, execution_id: str) -> dict:
        found = self.find(execution_id)
        if not found:
            raise not_found(f'no execution {execution_id} here')
        return found

    def list(self) -> List[dict]:
        out = [self.find(execution_id) for execution_id in _id_file_list(self.dir, '.yaml')]
        return sorted((one for one in out if one), key=lambda one: ((one.get('stateList') or [{}])[0].get('time') or '', one['id']), reverse=True)

    def _write(self, record: dict) -> dict:
        write_guard()
        dir_make(self.dir)
        yaml_write_atomic(self._file(record['id']), record)
        return record

    def begin(self, action: str, kind_version: int, param: dict, input_list: List[dict]) -> dict:
        return self._write({'format': EXECUTION_FORMAT, 'id': id_new(), 'action': action, 'kindVersion': kind_version,
                            'stateList': [{'state': STATE_RUNNING, 'time': time_now()}], 'param': param, 'inputList': input_list, 'outputList': []})

    def state_add(self, execution_id: str, state: str, error: str = '') -> dict:
        if state not in STATE_LIST:
            raise invalid(f'the state of an execution is one of {", ".join(STATE_LIST)}')
        record = self.get(execution_id)
        record['stateList'].append({'state': state, 'time': time_now(), **({'error': error} if error else {})})
        return self._write(record)

    def finish(self, execution_id: str, output_list: List[dict], summary: Optional[dict] = None) -> dict:
        record = self.get(execution_id)
        record['outputList'] = output_list
        if summary:
            record['summary'] = summary
        record['stateList'].append({'state': STATE_DONE, 'time': time_now()})
        return self._write(record)

    def remove(self, execution_id: str) -> dict:
        record = self.get(execution_id)
        write_guard()
        os.remove(self._file(execution_id))
        return record


def execution_state_of(record: dict) -> dict:
    """the state of an execution now: the latest of its history ({ state, time, error? })"""
    return dict((record.get('stateList') or [{'state': STATE_INTERRUPTED, 'time': ''}])[-1])


class ExportFolder:
    def __init__(self, folder: str):
        self.dir = folder

    def add(self, export: str, item_ref: dict, param: dict, file_name: str, size: int, input_list: Optional[List[dict]] = None) -> dict:
        write_guard()
        dir_make(self.dir)
        record = {'format': EXPORT_FORMAT, 'id': id_new(), 'export': export, 'item': item_ref, **({'inputList': input_list} if input_list else {}), 'param': param, 'time': time_now(),
                  'fileName': file_name, 'size': size}
        yaml_write_atomic(os.path.join(self.dir, f'{record["id"]}.yaml'), record)
        return record

    def list(self) -> List[dict]:
        out = [yaml_read(os.path.join(self.dir, f'{export_id}.yaml')) for export_id in _id_file_list(self.dir, '.yaml')]
        return sorted((one for one in out if one), key=lambda one: (one.get('time') or '', one['id']), reverse=True)
