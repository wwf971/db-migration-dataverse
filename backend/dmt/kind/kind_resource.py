"""A resource of a kind, as the framework asks it (doc/dmt_core_resource.md#one-api): what it holds, what it does,
what it wrote for people. Each kind keeps its own data its own way (principle 2) and answers the same questions.

    Resource                      what a kind gives: one resource of it
      ref                         { kind, id, name }: how it is named everywhere
      item_list(type?), item_find(id), item_get(id), item_read(id, version?), item_version_list(id)
      item_load(type, data, name, file), item_copy(type, data, name, from), item_remove(id), item_rename(id, name)
      item_digest(type, data)                 what the record of an item says of its data beside its name: { summary?,
                                  text?, status? } (a few figures, a few words, a state: what a list and a graph draw
                                  of it without reading it). A kind's own to give; nothing by default
      item_of_before(type, data, said)        the data of an item as a file written before this kind was made holds
                                  it, brought to what the type says now (kind_before.py)
      action_run(action, param, input)        an execution; an action not recorded: { answer }
      action_run_taken(action, param, taken, said), export_run_taken(…)   the same on what was handed over
                                  already (the host of a plugin: kind_host.py)
      execution_list(), execution_get(id), execution_remove(id)
      export_run(export, item, param, input)  { data: bytes, fileName, mediaType, record }
      export_record_list()
    PluginResource(Resource)      the instance of a plugin: everything in its folder of the workspace (kind_store.py).
                                  A plugin's code is a class of it, giving what its declaration names:
                                    action_{id}(param, input) -> { output name: { data, name? }, summary? }
                                    export_{id}(param, item, input) -> { data: bytes, fileName?, summary? }
                                  input, item: { ref, data, record } of what was handed over
    kind_implement(kind id)       a class given as the code of a kind of the core
    resource_class_of(kind)       the code of a kind in this program; None: it has none here
    resource_list(project, kind?) the resources there are: [{ kind, id, name }]
    resource_open(project, ref)   one of them
"""
from __future__ import annotations

import importlib
import os
import sys
from typing import Any, Dict, List, Optional, Type

from dmt.core.error import DmtError, invalid, not_found, refused
from dmt.kind.kind_declare import kind_set, param_checked
from dmt.kind.kind_store import (STATE_FAILED, ExecutionFolder, ExportFolder, InstanceFolder, ItemFolder, INSTANCE_FOLDER)


def item_ref_of(resource_ref: dict, record: dict, part: str = '', version: str = '') -> dict:
    """an item named (doc/dmt_core_resource.md#references); version: of a document kept in versions, the one named
    (its hash is then that version's, which never changes: none is written)"""
    return {'resource': {key: resource_ref.get(key) for key in ('kind', 'id', 'name')}, 'item': record['id'], 'type': record['type'], 'name': record.get('name') or '',
            **({'version': version} if version else {'hash': record['hash']} if record.get('hash') else {}), **({'part': part} if part else {})}


class Resource:
    kind_id = ''

    def __init__(self, project, resource_id: str):
        self.project = project
        self.id = resource_id
        self.kinds = kind_set()
        self.types = self.kinds.types
        self.kind = self.kinds.get(self.kind_id)

    # ---------- what a kind says of itself

    @classmethod
    def resource_list(cls, project, kind: dict) -> List[dict]:
        raise NotImplementedError

    @property
    def name(self) -> str:
        return self.id

    @property
    def ref(self) -> dict:
        return {'kind': self.kind_id, 'id': self.id, 'name': self.name}

    def item_list(self, type_ref: Optional[str] = None) -> List[dict]:
        return []

    def item_find(self, item_id: str) -> Optional[dict]:
        return next((one for one in self.item_list() if one['id'] == item_id), None)

    def item_read(self, item_id: str, version: str = '') -> Any:
        raise not_found(f'{self.name} holds no item {item_id}')

    def item_version_list(self, item_id: str) -> List[dict]:
        """the versions of an item kept in versions, the newest first: [{ version, time, isHead }] with what the
        kind says of each; an item kept in none has none"""
        return []

    def item_version_has(self, item_id: str, version: str) -> bool:
        """whether an item kept in versions still has the one named"""
        return any(one.get('version') == version for one in self.item_version_list(item_id))

    def item_digest(self, type_ref: str, data: Any) -> dict:
        return {}

    def item_of_before(self, type_ref: str, data: Any, said: dict) -> Any:
        return data

    def item_hold(self, type_ref: str, data: Any, name: str, origin: dict) -> dict:
        raise refused(f'{self.kind["label"]} holds no item made this way')

    def item_remove(self, item_id: str) -> dict:
        raise refused(f'nothing is removed from {self.kind["label"]} this way')

    def item_rename(self, item_id: str, name: str) -> dict:
        raise refused(f'nothing is renamed in {self.kind["label"]} this way')

    def execution_store(self):
        """where its executions are kept, as an ExecutionFolder answers; None: it keeps none this way"""
        return None

    def export_store(self):
        return None

    # ---------- what the framework does the same for every kind

    def item_get(self, item_id: str) -> dict:
        found = self.item_find(item_id)
        if not found:
            raise not_found(f'{self.name} holds no item {item_id}')
        return found

    def item_load(self, type_ref: str, data: Any, name: str, file: dict) -> dict:
        """an item loaded from a file: held, saying the file; removed whenever asked"""
        return self._item_taken_in(type_ref, data, name, {'by': 'file', 'file': file}, 'the file')

    def item_copy(self, type_ref: str, data: Any, name: str, from_ref: dict) -> dict:
        """an item another resource holds, copied in (localized): held, saying what it was copied from, and kept when
        that is removed; removed whenever asked. A kind keeps a copy of what it loads from a file"""
        base = self.types.base_of(type_ref)
        if base and base['form'] == 'data' and isinstance(data, dict) and self.types.type_of(data) is None:
            # a part taken out of a larger item says nothing of its type (the type holding it does): an item of its own says it
            data = {'format': base['ref'], **data}
        return self._item_taken_in(type_ref, data, name, {'by': 'copy', 'from': from_ref}, name or 'it')

    def _item_taken_in(self, type_ref: str, data: Any, name: str, origin: dict, what: str) -> dict:
        hold = self.kinds.hold_of(self.kind, type_ref)
        if not hold or not hold['isLoadable']:
            loadable = ", ".join(each['type'] for each in self.kind['holdList'] if each['isLoadable']) or "nothing"
            raise invalid(f'{self.kind["label"]} loads no {type_ref}: it loads {loadable}' if origin['by'] == 'file'
                          else f'{self.kind["label"]} keeps no copy of {type_ref}: it keeps copies of {loadable}')
        problem_list = self.types.check(data, type_ref)
        if problem_list:
            first = problem_list[0]
            raise invalid(f'{what} holds no {hold["label"].lower()}: {first["at"] or "it"}: {first["message"]}' + (f' (and {len(problem_list) - 1} more)' if len(problem_list) > 1 else ''))
        return self.item_hold(type_ref, data, name, origin)

    def _input_take(self, declared_list: List[dict], given: Optional[dict], what: str):
        from dmt.kind.kind_find import input_resolve
        given = dict(given or {})
        unknown = [name for name in given if name not in {put['name'] for put in declared_list}]
        if unknown:
            raise invalid(f'{what} takes no {", ".join(unknown)}: it takes {", ".join(put["name"] for put in declared_list) or "nothing"}')
        taken: Dict[str, Any] = {}
        said: List[dict] = []
        for put in declared_list:
            ref = given.get(put['name'])
            if ref in (None, '', []):
                if not put['isOptional']:
                    raise invalid(f'{what} needs {put["label"]}: {put["type"]}')
                continue
            if put['isMany']:
                each_list = [input_resolve(self.project, one, put['type']) for one in (ref if isinstance(ref, list) else [ref])]
                taken[put['name']] = each_list
                said.extend({'name': put['name'], 'ref': each['ref']} for each in each_list)
            else:
                if isinstance(ref, list):
                    raise invalid(f'{what} takes one {put["label"]}: {len(ref)} were given')
                taken[put['name']] = input_resolve(self.project, ref, put['type'])
                said.append({'name': put['name'], 'ref': taken[put['name']]['ref']})
        return taken, said

    def action_code_has(self, action_id: str) -> bool:
        return hasattr(self, 'action_' + action_id.replace('-', '_'))

    def export_code_has(self, export_id: str) -> bool:
        return hasattr(self, 'export_' + export_id.replace('-', '_'))

    def action_run(self, action_id: str, param: Optional[dict] = None, input_by_name: Optional[dict] = None) -> dict:
        """an action run on what is found for it: what it takes resolved here, then handed over (action_run_taken)"""
        action = self.kinds.action_of(self.kind, action_id)
        what = f'{action["label"]} of {self.kind["label"]}'
        param = param_checked(action['paramSchema'], param, what)
        if not self.action_code_has(action_id):
            raise refused(f'{what} has no code in this program')
        taken, said = self._input_take(action['inputList'], input_by_name, what)
        return self.action_run_taken(action, param, taken, said)

    def action_run_taken(self, action: dict, param: dict, taken: dict, said: List[dict]) -> dict:
        """an action run on what it was handed (taken: { name: { ref, data, record } }; said: what the execution
        names of it): its execution, or { answer } of an action not recorded"""
        what = f'{action["label"]} of {self.kind["label"]}'
        method = getattr(self, 'action_' + action['id'].replace('-', '_'))
        store = self.execution_store() if action['isRecorded'] else None
        if store is None:
            return {'answer': method(param, taken)}
        execution = store.begin(action['id'], self.kind['version'], param, said)
        try:
            answer = method(param, taken) or {}
            output_list = []
            for put in action['outputList']:
                given = answer.get(put['name'])
                if not isinstance(given, dict) or 'data' not in given:
                    raise invalid(f'{what} gave no {put["label"]}')
                problem_list = self.types.check(given['data'], put['type'])
                if problem_list:
                    raise invalid(f'{what} gave what is no {put["type"]}: {problem_list[0]["at"] or "it"}: {problem_list[0]["message"]}')
                record = self.item_hold(put['type'], given['data'], str(given.get('name') or ''), {'by': 'execution', 'execution': execution['id'], 'output': put['name']})
                output_list.append({'name': put['name'], 'ref': item_ref_of(self.ref, record)})
            return store.finish(execution['id'], output_list, answer.get('summary'))
        except DmtError as error:
            # what a run meets is the state of its execution, with why: never an exception of the caller
            return store.state_add(execution['id'], STATE_FAILED, error.message)
        except Exception as error:  # noqa: BLE001
            return store.state_add(execution['id'], STATE_FAILED, f'{type(error).__name__}: {error}')

    def execution_list(self) -> List[dict]:
        store = self.execution_store()
        return store.list() if store else []

    def execution_find(self, execution_id: str) -> Optional[dict]:
        store = self.execution_store()
        return store.find(execution_id) if store else None

    def execution_get(self, execution_id: str) -> dict:
        found = self.execution_find(execution_id)
        if not found:
            raise not_found(f'{self.name} keeps no execution {execution_id}')
        return found

    def execution_remove(self, execution_id: str) -> dict:
        """an execution removed: the items it gave stay, and say their origin is gone"""
        store = self.execution_store()
        if not store:
            raise not_found(f'{self.name} keeps no execution {execution_id}')
        return store.remove(execution_id)

    def export_run(self, export_id: str, item_ref: dict, param: Optional[dict] = None, input_by_name: Optional[dict] = None) -> dict:
        """a special export written: its bytes, the name of its file, the record kept of it. Never held. What it is
        an export of, and what else it is told, is resolved here, then handed over (export_run_taken)"""
        from dmt.kind.kind_find import input_resolve
        export = self.kinds.export_of(self.kind, export_id)
        what = f'{export["label"]} of {self.kind["label"]}'
        param = param_checked(export['paramSchema'], param, what)
        if not self.export_code_has(export_id):
            raise refused(f'{what} has no code in this program')
        item = input_resolve(self.project, item_ref, export['of'])
        taken, said = self._input_take(export['inputList'], input_by_name, what)
        return self.export_run_taken(export, param, item, taken, said)

    def export_run_taken(self, export: dict, param: dict, item: dict, taken: dict, said: List[dict]) -> dict:
        method = getattr(self, 'export_' + export['id'].replace('-', '_'))
        answer = method(param, item, taken)
        data = answer['data'] if isinstance(answer['data'], bytes) else str(answer['data']).encode('utf-8')
        file_name = str(answer.get('fileName') or f'{export["id"]}{export["gives"]["extension"]}')
        if not file_name.lower().endswith(export['gives']['extension'].lower()):
            file_name += export['gives']['extension']
        store = self.export_store()
        record = store.add(export['id'], item['ref'], {key: value for key, value in param.items() if key not in (answer.get('paramUnloggedList') or [])}, file_name, len(data), said) if store else None
        return {'data': data, 'fileName': file_name, 'mediaType': export['gives']['mediaType'], 'record': record, **({'summary': answer['summary']} if answer.get('summary') else {})}

    def export_record_list(self) -> List[dict]:
        store = self.export_store()
        return store.list() if store else []


class PluginResource(Resource):
    """The instance of a plugin in a workspace: one, with the id of its plugin, there once it wrote something"""

    def __init__(self, project, resource_id: str = ''):
        super().__init__(project, resource_id or self.kind_id)
        if self.id != self.kind_id:
            raise not_found(f'{self.kind["label"]} has one instance a workspace: {self.kind_id}')
        self.instance = InstanceFolder(project.path(INSTANCE_FOLDER, self.id))
        self.items = ItemFolder(self.instance.path('item'), self.types)
        self.executions = ExecutionFolder(self.instance.path('execution'))
        self.exports = ExportFolder(self.instance.path('export'))

    @classmethod
    def resource_list(cls, project, kind: dict) -> List[dict]:
        return [{'kind': kind['id'], 'id': kind['id'], 'name': kind['label']}]

    @property
    def name(self) -> str:
        return self.kind['label']

    def item_list(self, type_ref: Optional[str] = None) -> List[dict]:
        return self.items.list(type_ref)

    def item_find(self, item_id: str) -> Optional[dict]:
        return self.items.find(item_id)

    def item_read(self, item_id: str, version: str = '') -> Any:
        return self.items.data_of(item_id)

    def item_hold(self, type_ref: str, data: Any, name: str, origin: dict) -> dict:
        if not self.kinds.hold_of(self.kind, type_ref):
            raise invalid(f'{self.kind["label"]} holds no {type_ref}')
        self.instance.ensure(self.kind_id, self.kind['version'], self.kind['label'])
        digest = self.item_digest(type_ref, data) or {}
        return self.items.put(type_ref, data, name, origin, extra={key: digest[key] for key in ('summary', 'text', 'status') if digest.get(key)})

    def item_remove(self, item_id: str) -> dict:
        return self.items.remove(item_id)

    def item_rename(self, item_id: str, name: str) -> dict:
        return self.items.rename(item_id, name)

    def execution_store(self):
        self.instance.ensure(self.kind_id, self.kind['version'], self.kind['label'])
        return self.executions

    def execution_list(self) -> List[dict]:
        return self.executions.list()

    def execution_find(self, execution_id: str) -> Optional[dict]:
        return self.executions.find(execution_id)

    def execution_remove(self, execution_id: str) -> dict:
        return self.executions.remove(execution_id)

    def export_store(self):
        self.instance.ensure(self.kind_id, self.kind['version'], self.kind['label'])
        return self.exports

    def export_record_list(self) -> List[dict]:
        return self.exports.list()


_class_by_kind: Dict[str, Type[Resource]] = {}
_hosted_by_kind: Dict[str, Type[Resource]] = {}
_module_by_kind: Dict[str, Any] = {}


def kind_implement(kind_id: str):
    """a class given as the code of a kind (a kind of the core; a plugin's is found by its declaration)"""
    def wrap(cls):
        cls.kind_id = kind_id
        _class_by_kind[kind_id] = cls
        return cls
    return wrap


def resource_class_of(kind: dict) -> Optional[Type[Resource]]:
    if not kind.get('isPlugin'):
        # the kinds of the core give their code themselves (kind_implement), once their modules are loaded
        from dmt.kind import core_connection, core_database  # noqa: F401
    else:
        # a plugin run through its host: one of another language, or one this program is told to run so
        from dmt.kind.kind_host import hosted_class_of, kind_is_hosted
        if kind_is_hosted(kind):
            if kind['id'] not in _hosted_by_kind:
                _hosted_by_kind[kind['id']] = hosted_class_of(kind)
            return _hosted_by_kind[kind['id']]
    found = _class_by_kind.get(kind['id'])
    if found:
        return found
    said = (kind.get('implement') or {}).get('python')
    if not said or not said.get('module'):
        return None
    folder = os.path.join(kind['dir'], str(said.get('path') or 'python'))
    key = f'{folder}:{said["module"]}'
    module = _module_by_kind.get(key)
    if module is None:
        if folder not in sys.path:
            sys.path.insert(0, folder)
        module = importlib.import_module(said['module'])
        _module_by_kind[key] = module
    cls = getattr(module, 'Resource', None)
    if not (isinstance(cls, type) and issubclass(cls, Resource)):
        raise invalid(f'the code of {kind["label"]} gives no class Resource ({said["module"]})')
    cls.kind_id = kind['id']
    return cls


def resource_list(project, kind_id: Optional[str] = None) -> List[dict]:
    kinds = kind_set()
    out: List[dict] = []
    for kind in ([kinds.get(kind_id)] if kind_id else kinds.list()):
        cls = resource_class_of(kind)
        if cls:
            out.extend(cls.resource_list(project, kind))
    return out


def resource_open(project, ref: Any) -> Resource:
    if not isinstance(ref, dict) or not ref.get('kind'):
        raise invalid('a resource is named { kind, id }')
    kind = kind_set().get(ref['kind'])
    cls = resource_class_of(kind)
    if not cls:
        raise refused(f'{kind["label"]} has no code in this program')
    return cls(project, str(ref.get('id') or ''))
