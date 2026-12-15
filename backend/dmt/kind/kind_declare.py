"""A kind of resource declared once (doc/dmt_core_resource.md#a-kind): the items it holds by type, its actions with
what each takes and gives, its slots, its special exports, where its code is. One file a kind (dmt.kind/1):
plugin.yaml of a plugin's folder, core/{kind}.yaml here for a kind of the core; the types it declares in the folder
it names (typeDir), read into the one type set of the program (types/README.md).

    kind_read(data, where)        a declaration checked and made whole; refused in words (KindDeclareError)
                                  holdList    [{ type, label, labelMany?, node?, isLoadable?, isLoadedOnly?, isVersioned? }]
                                              node: its word in paths: an item of it is a node of the graph of a
                                              tool, at {the plugin}/{node}/{item} (kind_graph.py)
                                  beforeList  [{ of, part, type }]: what a file written before this kind was made
                                              carries of it (a part of the file of a database), loaded as an item of
                                              this kind (kind_before.py)
    KindSet                       the kinds of a program and their types
      load_folder(folder)         a kind's folder: its declaration and its types
      get(id), list()
      action_of(kind, id), export_of(kind, id), hold_of(kind, type)
    kind_set()                    the set of this program: the kinds of the core, then the plugins found
    plugin_dir_list()             the folders plugins are found in: DMT_PLUGIN_DIR (several, by the path separator),
                                  else plugins/ beside the backend
    kind_set_reset()              the set read again at its next use (a test naming other folders)
"""
from __future__ import annotations

import os
import re
import threading
from typing import Any, Dict, List, Optional

from dmt.core.error import invalid, not_found
from dmt.type_package import type_package_ensure
from dmt.util.fileio import yaml_read

type_package_ensure()
from type_system import TypeDeclareError, TypeSet, ref_parse, schema_keyword_problem  # noqa: E402

KIND_FORMAT = 'dmt.kind/1'
KIND_FILE_PLUGIN = 'plugin.yaml'
KIND_ID_PATTERN = re.compile(r'^[a-z][a-z0-9]*(-[a-z0-9]+)*$')
NAME_PATTERN = re.compile(r'^[a-z][A-Za-z0-9]*$')
KEY_LIST = ['format', 'id', 'label', 'what', 'version', 'icon', 'isPlugin', 'typeDir', 'holdList', 'slotList', 'actionList', 'exportList', 'beforeList', 'implement']
LANGUAGE_LIST = ['python', 'rust']
CORE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'core')
BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class KindDeclareError(Exception):
    """a declaration of a kind that does not read: a mistake of whoever wrote it"""


def kind_read(data: Any, where: str) -> dict:
    def refuse(message: str):
        raise KindDeclareError(f'{where}: {message}')

    def type_checked(value: Any, what: str) -> str:
        if not ref_parse(value):
            refuse(f'{what} names a type, as id/version')
        return value

    def schema_checked(value: Any, what: str) -> dict:
        if value is None:
            return {'type': 'object'}
        problem = schema_keyword_problem(value)
        if problem:
            refuse(f'{what}: {problem}')
        return value

    if not isinstance(data, dict) or data.get('format') != KIND_FORMAT:
        refuse(f'no declaration of a kind (format: {KIND_FORMAT})')
    for key in data:
        if key not in KEY_LIST:
            refuse(f'{key} is no key of a kind ({", ".join(KEY_LIST)})')
    kind_id = data.get('id')
    if not isinstance(kind_id, str) or not KIND_ID_PATTERN.match(kind_id):
        refuse('id is lowercase words joined by hyphens')
    version = data.get('version', 1)
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        refuse('version is a whole number, 1 or more')
    one: Dict[str, Any] = {'id': kind_id, 'label': str(data.get('label') or kind_id), 'what': str(data.get('what') or ''), 'version': version,
                           'icon': str(data.get('icon') or ''), 'isPlugin': bool(data.get('isPlugin')), 'typeDir': str(data.get('typeDir') or '')}
    one['holdList'] = []
    for each in data.get('holdList') or []:
        if not isinstance(each, dict):
            refuse('holdList is a list of { type, label }')
        node = str(each.get('node') or '')
        if node and not KIND_ID_PATTERN.match(node):
            refuse('node of a holdList entry is its word in paths: lowercase words joined by hyphens')
        label = str(each.get('label') or each.get('type'))
        one['holdList'].append({'type': type_checked(each.get('type'), 'holdList'), 'label': label, 'labelMany': str(each.get('labelMany') or f'{label}s'), 'node': node,
                                'isLoadable': bool(each.get('isLoadable')), 'isLoadedOnly': bool(each.get('isLoadedOnly')), 'isVersioned': bool(each.get('isVersioned'))})
    one['slotList'] = []
    for each in data.get('slotList') or []:
        if not isinstance(each, dict) or not NAME_PATTERN.match(str(each.get('name') or '')) or not KIND_ID_PATTERN.match(str(each.get('kind') or '')):
            refuse('slotList is a list of { name, kind }')
        one['slotList'].append({'name': each['name'], 'kind': each['kind'], 'isMany': bool(each.get('isMany')), 'isOptional': bool(each.get('isOptional')), 'what': str(each.get('what') or '')})
    one['actionList'] = []
    for each in data.get('actionList') or []:
        if not isinstance(each, dict) or not KIND_ID_PATTERN.match(str(each.get('id') or '')):
            refuse('an action has an id: lowercase words joined by hyphens')
        action = {'id': each['id'], 'label': str(each.get('label') or each['id']), 'what': str(each.get('what') or ''), 'isRecorded': each.get('isRecorded', True) is not False,
                  'paramSchema': schema_checked(each.get('paramSchema'), f'the parameters of {each["id"]}'), 'inputList': [], 'outputList': []}
        for key in each:
            if key not in ('id', 'label', 'what', 'isRecorded', 'paramSchema', 'inputList', 'outputList', 'implement'):
                refuse(f'{key} is no key of an action')
        name_set = set()
        for way, target in (('inputList', action['inputList']), ('outputList', action['outputList'])):
            for put in each.get(way) or []:
                if not isinstance(put, dict) or not NAME_PATTERN.match(str(put.get('name') or '')) or put['name'] in name_set:
                    refuse(f'{way} of {each["id"]} is a list of {{ name, type }}, each name once')
                name_set.add(put['name'])
                said = {'name': put['name'], 'type': type_checked(put.get('type'), f'{put["name"]} of {each["id"]}'), 'label': str(put.get('label') or put['name'])}
                if way == 'inputList':
                    said.update({'isOptional': bool(put.get('isOptional')), 'isMany': bool(put.get('isMany'))})
                target.append(said)
        one['actionList'].append(action)
    one['exportList'] = []
    for each in data.get('exportList') or []:
        if not isinstance(each, dict) or not KIND_ID_PATTERN.match(str(each.get('id') or '')):
            refuse('a special export has an id: lowercase words joined by hyphens')
        gives = each.get('gives') or {}
        if not isinstance(gives, dict) or not str(gives.get('extension') or '').startswith('.'):
            refuse(f'the special export {each["id"]} says what it gives: {{ extension: .xlsx }}')
        also_list = []
        for put in each.get('inputList') or []:
            # what else it is told as items (a scope to narrow by): found by type, as the inputs of an action
            if not isinstance(put, dict) or not NAME_PATTERN.match(str(put.get('name') or '')) or put['name'] in {said['name'] for said in also_list}:
                refuse(f'inputList of {each["id"]} is a list of {{ name, type }}, each name once')
            also_list.append({'name': put['name'], 'type': type_checked(put.get('type'), f'{put["name"]} of {each["id"]}'), 'label': str(put.get('label') or put['name']),
                              'isOptional': bool(put.get('isOptional')), 'isMany': bool(put.get('isMany'))})
        one['exportList'].append({'id': each['id'], 'label': str(each.get('label') or each['id']), 'what': str(each.get('what') or ''), 'of': type_checked(each.get('of'), f'of of {each["id"]}'),
                                  'gives': {'extension': gives['extension'], 'mediaType': str(gives.get('mediaType') or '')}, 'inputList': also_list,
                                  'paramSchema': schema_checked(each.get('paramSchema'), f'the parameters of {each["id"]}')})
    one['beforeList'] = []
    for each in data.get('beforeList') or []:
        # what a file written before this kind was made carries of it: a part of the file of another kind
        if not isinstance(each, dict) or not KIND_ID_PATTERN.match(str(each.get('of') or '')) or not str(each.get('part') or '').startswith('.'):
            refuse('beforeList is a list of { of: the kind of a file, part: a part of it (.table-order.*), type }')
        one['beforeList'].append({'of': each['of'], 'part': str(each['part']), 'type': type_checked(each.get('type'), 'beforeList')})
    for name, what in (('actionList', 'action'), ('exportList', 'special export')):
        id_list = [each['id'] for each in one[name]]
        if len(set(id_list)) != len(id_list):
            refuse(f'two {what}s of one id')
    implement = data.get('implement') or {}
    if not isinstance(implement, dict) or any(language not in LANGUAGE_LIST or not isinstance(said, dict) for language, said in implement.items()):
        refuse(f'implement says where its code is, by language ({", ".join(LANGUAGE_LIST)})')
    one['implement'] = {language: dict(said) for language, said in implement.items()}
    return one


class KindSet:
    def __init__(self):
        self.types = TypeSet()
        self._by_id: Dict[str, dict] = {}

    def load_folder(self, folder: str, file_name: str = KIND_FILE_PLUGIN) -> dict:
        path = os.path.join(folder, file_name)
        one = kind_read(yaml_read(path), path)
        return self._add(one, folder)

    def load_core(self) -> List[dict]:
        """the kinds of the core: a file each in core/, their types together in core/type/"""
        out = []
        type_dir = os.path.join(CORE_DIR, 'type')
        if os.path.isdir(type_dir):
            try:
                self.types.load(type_dir, by='core')
            except TypeDeclareError as error:
                raise KindDeclareError(str(error))
        for name in sorted(os.listdir(CORE_DIR)):
            if name.endswith('.yaml'):
                path = os.path.join(CORE_DIR, name)
                out.append(self._add({**kind_read(yaml_read(path), path), 'typeDir': ''}, CORE_DIR))
        return out

    def _add(self, one: dict, folder: str) -> dict:
        if one['id'] in self._by_id:
            raise KindDeclareError(f'{folder}: the kind {one["id"]} is declared already ({self._by_id[one["id"]]["dir"]})')
        one['dir'] = folder
        if one['typeDir']:
            type_dir = os.path.join(folder, one['typeDir'])
            if not os.path.isdir(type_dir):
                raise KindDeclareError(f'{folder}: its folder of types, {one["typeDir"]}, is not there')
            try:
                self.types.load(type_dir, by=one['id'])
            except TypeDeclareError as error:
                raise KindDeclareError(str(error))
        self._by_id[one['id']] = one
        return one

    def get(self, kind_id: str) -> dict:
        found = self._by_id.get(str(kind_id or ''))
        if not found:
            raise not_found(f'no kind {kind_id}: this program has {", ".join(sorted(self._by_id)) or "none"}')
        return found

    def find(self, kind_id: str) -> Optional[dict]:
        return self._by_id.get(str(kind_id or ''))

    def list(self) -> List[dict]:
        return [self._by_id[key] for key in sorted(self._by_id, key=lambda key: (self._by_id[key]['isPlugin'], key))]

    def problems(self) -> List[dict]:
        """what the kinds name that is not declared: a type held, taken, given or exported that no folder declares"""
        out = list(self.types.problems())
        for one in self.list():
            named = [each['type'] for each in one['holdList']] + [each['of'] for each in one['exportList']] + [put['type'] for each in one['exportList'] for put in each['inputList']]
            named += [put['type'] for action in one['actionList'] for put in action['inputList'] + action['outputList']]
            for ref in sorted(set(named)):
                if not self.types.get(ref):
                    out.append({'kind': one['id'], 'code': 'type-unknown', 'message': f'the kind {one["id"]} names {ref}, which is not declared here'})
        return out

    def action_of(self, kind: dict, action_id: str) -> dict:
        found = next((each for each in kind['actionList'] if each['id'] == action_id), None)
        if not found:
            raise not_found(f'{kind["label"]} has no action {action_id}: it has {", ".join(each["id"] for each in kind["actionList"]) or "none"}')
        return found

    def export_of(self, kind: dict, export_id: str) -> dict:
        found = next((each for each in kind['exportList'] if each['id'] == export_id), None)
        if not found:
            raise not_found(f'{kind["label"]} has no special export {export_id}: it has {", ".join(each["id"] for each in kind["exportList"]) or "none"}')
        return found

    def hold_of(self, kind: dict, type_ref: str) -> Optional[dict]:
        return next((each for each in kind['holdList'] if each['type'] == type_ref), None)

    def describe(self, kind: dict) -> dict:
        return {key: value for key, value in kind.items() if key != 'dir'}


def plugin_dir_list() -> List[str]:
    said = os.environ.get('DMT_PLUGIN_DIR')
    if said:
        return [one for one in said.split(os.pathsep) if one]
    return [os.path.join(os.path.dirname(BACKEND_DIR), 'plugins')]


_set: Optional[KindSet] = None
_set_lock = threading.RLock()


def kind_set() -> KindSet:
    global _set
    with _set_lock:
        if _set is None:
            made = KindSet()
            made.load_core()
            for folder in plugin_dir_list():
                if not os.path.isdir(folder):
                    continue
                for name in sorted(os.listdir(folder)):
                    if os.path.isfile(os.path.join(folder, name, KIND_FILE_PLUGIN)):
                        made.load_folder(os.path.join(folder, name))
            _set = made
        return _set


def kind_set_reset() -> None:
    global _set
    with _set_lock:
        _set = None


def param_checked(schema: dict, param: Optional[dict], what: str) -> dict:
    """the parameters of an action or a special export held against what it declares: refused in words"""
    from type_system import schema_check
    value = dict(param or {})
    found = schema_check(schema, value)
    if found:
        first = found[0]
        raise invalid(f'{what}: {first["at"] or "its parameters"}: {first["message"]}')
    return value
