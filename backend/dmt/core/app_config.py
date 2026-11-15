"""The semantic config of the app (doc/dmt_core_config.md): a frontend object of the type app-config
(react-doc package app-config) in the doc page of the workspace, whose items are config layers,
stacked into the final config.

    config object
      item/shared/  layers kept by git          { label, order, isDisabled, value }
      item/local/   layers of this checkout (the default partition, kept out of git)
      declare.db-migration-tool                 the keys (app_config_declare.yaml), written by the tool

The rules of the stack are react-doc's (package app-config, doc/README.md); config_stack mirrors
appConfigStack of AppConfigData.js and is checked against the cases the package ships with
(comp-mdx/app-config/app-config-case.json; tests/test_app_config.py).
"""
from __future__ import annotations

import math
import os
from typing import Any, Dict, List, Optional

from dmt.core.error import invalid, not_found
from dmt.util.fileio import yaml_read

TYPE_CONFIG = 'app-config.config'
KIND_LAYER = 'config-layer'
KIND_DECLARE = 'config-declare'
PARTITION_DECLARED_LIST = ['shared', 'local']
PARTITION_DEFAULT = 'local'
DECLARE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'app_config_declare.yaml')
TYPE_LIST = ['boolean', 'number', 'string', 'enum', 'string-list']

_declare_cache: Dict[str, Any] = {}


def declare_read() -> dict:
    stamp = os.stat(DECLARE_FILE).st_mtime_ns
    if _declare_cache.get('stamp') != stamp:
        _declare_cache['stamp'] = stamp
        _declare_cache['data'] = yaml_read(DECLARE_FILE, {}) or {}
    return _declare_cache['data']


# ---------- the stack: the rules of react-doc's package app-config

def value_check(declare: dict, value: Any) -> str:
    """'' when the value is of the declared type, else the kind of problem: type, range, enum"""
    kind = declare.get('type')
    if kind == 'boolean':
        return '' if isinstance(value, bool) else 'type'
    if kind == 'number':
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            return 'type'
        if declare.get('min') is not None and value < declare['min']:
            return 'range'
        if declare.get('max') is not None and value > declare['max']:
            return 'range'
        return ''
    if kind == 'string':
        return '' if isinstance(value, str) else 'type'
    if kind == 'enum':
        return '' if value in (declare.get('valueList') or []) else 'enum'
    if kind == 'string-list':
        return '' if isinstance(value, list) and all(isinstance(one, str) for one in value) else 'type'
    return 'type'


def _get_path(value: Any, part_list: List[str]):
    for part in part_list:
        if not isinstance(value, dict) or part not in value:
            return None
        value = value[part]
    return value


def _leaf_walk(value: Any, prefix: str, out: List[tuple]) -> None:
    if isinstance(value, dict):
        for key, sub in value.items():
            _leaf_walk(sub, f'{prefix}.{key}' if prefix else str(key), out)
    elif prefix:
        out.append((prefix, value))


def _stale_walk(value: dict, prefix: str, declared: set, prefix_set: set, out: List[tuple]) -> None:
    """(path, kind) of what a layer holds beside the declared keys, in the order of its mapping: a path
    that is no key and no prefix of one is stale; a value that is not a mapping where declared keys
    lie below needs one (type). Neither is walked into"""
    for key, sub in value.items():
        path = f'{prefix}.{key}' if prefix else str(key)
        if path in declared or sub is None:
            continue
        if path in prefix_set:
            if isinstance(sub, dict):
                _stale_walk(sub, path, declared, prefix_set, out)
            elif sub is not None:
                out.append((path, 'type'))
            continue
        out.append((path, 'stale'))


def partition_rank_list(layer_list: List[dict], partition_order: Optional[List[str]], partition_declared_list: List[str]) -> List[str]:
    present = sorted({str(one.get('partition') or '') for one in layer_list})
    out: List[str] = []
    for name in (partition_order or []) + list(partition_declared_list or []):
        if name not in out:
            out.append(name)
    for name in present:
        if name not in out:
            out.append(name)
    return out


def config_stack(declare_list: List[dict], layer_list: List[dict], partition_order: Optional[List[str]] = None,
                 partition_declared_list: Optional[List[str]] = None) -> dict:
    """{ value, sourceByKey, layerOrder, problemList }: the declared defaults, then every enabled layer
    in the order of the stack, a later one winning; a value not of its declared type, or of a key not
    declared, is a problem and is not taken"""
    declare_by: Dict[str, dict] = {}
    for one in declare_list or []:
        if one.get('key') and one['key'] not in declare_by:
            declare_by[one['key']] = one
    rank = {name: index for index, name in enumerate(partition_rank_list(layer_list, partition_order, partition_declared_list or []))}
    ordered = sorted(layer_list or [], key=lambda one: (rank.get(str(one.get('partition') or ''), len(rank)), one.get('order') or 0, str(one.get('key') or '')))
    value: Dict[str, Any] = {}
    source: Dict[str, dict] = {}
    problem_list: List[dict] = []
    for key, declare in declare_by.items():
        value[key] = declare.get('default')
        source[key] = {'isDefault': True}
    prefix_set = set()
    for key in declare_by:
        part_list = key.split('.')
        for index in range(1, len(part_list)):
            prefix_set.add('.'.join(part_list[:index]))

    def problem(layer: dict, key: str, kind: str, message: str) -> None:
        problem_list.append({'layer': layer.get('key'), 'partition': layer.get('partition'), 'key': key, 'kind': kind, 'message': message})

    for layer in ordered:
        if layer.get('isDisabled'):
            continue
        layer_value = layer.get('value') if isinstance(layer.get('value'), dict) else {}
        where = {'layer': layer.get('key'), 'partition': layer.get('partition')}
        if not declare_by:
            leaf_list: List[tuple] = []
            _leaf_walk(layer_value, '', leaf_list)
            for key, one in leaf_list:
                if one is None:
                    continue
                value[key] = one
                source[key] = dict(where)
            continue
        stale: List[tuple] = []
        _stale_walk(layer_value, '', set(declare_by), prefix_set, stale)
        for key, kind in stale:
            problem(layer, key, kind, f'{key} is not a key of the config' if kind == 'stale' else f'{key} holds keys of the config: a mapping, not a value')
        for key, declare in declare_by.items():
            one = _get_path(layer_value, key.split('.'))
            if one is None:
                continue
            kind = value_check(declare, one)
            if kind:
                problem(layer, key, kind, f'{key} is a {declare.get("type")}: {one!r} is not taken')
                continue
            value[key] = one
            source[key] = dict(where)
    return {'value': value, 'sourceByKey': source, 'layerOrder': [one.get('key') for one in ordered], 'problemList': problem_list}


def value_set(layer_value: Optional[dict], key: str, value: Any) -> dict:
    """a new nested mapping with the dotted key set; None removes it and the mappings left empty"""
    import copy
    out = copy.deepcopy(layer_value) if isinstance(layer_value, dict) else {}
    part_list = key.split('.')
    if value is None:
        chain = [out]
        for part in part_list[:-1]:
            nxt = chain[-1].get(part) if isinstance(chain[-1], dict) else None
            if not isinstance(nxt, dict):
                return out
            chain.append(nxt)
        chain[-1].pop(part_list[-1], None)
        for index in range(len(part_list) - 2, -1, -1):
            if not chain[index + 1]:
                chain[index].pop(part_list[index], None)
        return out
    node = out
    for part in part_list[:-1]:
        if not isinstance(node.get(part), dict):
            node[part] = {}
        node = node[part]
    node[part_list[-1]] = value
    return out


# ---------- the config object of a workspace

class AppConfig:
    def __init__(self, project):
        self.project = project
        self._obj = None
        self._is_read = False

    @property
    def obj(self):
        from dmt.schema.frontend_object import FrontendObject, object_list
        if not self._is_read:
            self._is_read = True
            ref = str(self.project.data.get('configObject') or '')
            self._obj = None
            if ref:
                try:
                    self._obj = FrontendObject(self.project.doc_dir, ref)
                except Exception:
                    self._obj = None
            if self._obj is None:
                found = next((one for one in object_list(self.project.doc_dir) if one['type'] == TYPE_CONFIG), None)
                if found:
                    self._obj = FrontendObject(self.project.doc_dir, found['id'])
                    self.project.update({'configObject': self._obj.ref})
        return self._obj

    def writer(self):
        from dmt.schema.frontend_object_write import ObjectWriter, object_create, partition_ensure
        if not self.obj:
            created = object_create(self.project.doc_dir, TYPE_CONFIG, 'Config', 'The config layers of db-migration-tool (doc/dmt_core_config.md)', {})
            partition_ensure(created, PARTITION_DEFAULT)
            self.project.update({'configObject': created.ref})
            self._obj = created
        return ObjectWriter(self.project.doc_dir, self._obj.id)

    def _reread(self, writer) -> None:
        self._obj = writer.obj

    def declare_list(self) -> List[dict]:
        return list(declare_read().get('keyList') or [])

    def layer_list(self) -> List[dict]:
        if not self.obj:
            return []
        out = []
        for record in self.obj.asset_list:
            if record.get('kind') != KIND_LAYER:
                continue
            data = self.obj.data_of(record['key']) or {}
            if not isinstance(data, dict):
                data = {}
            out.append({'key': record['key'], 'partition': record.get('partition') or '', 'label': data.get('label') or record['key'],
                        'order': data.get('order') or 0, 'isDisabled': bool(data.get('isDisabled')), 'value': data.get('value') or {}})
        return out

    def get(self) -> dict:
        layer_list = self.layer_list()
        partition_order = ((self.obj.entry.get('metadata') or {}).get('partitionOrder') if self.obj else None) or None
        stack = config_stack(self.declare_list(), layer_list, partition_order, PARTITION_DECLARED_LIST)
        order = {key: index for index, key in enumerate(stack['layerOrder'])}
        return {**stack, 'layerList': sorted(layer_list, key=lambda one: order.get(one['key'], 0)), 'declareList': self.declare_list(),
                'object': self.obj.ref if self.obj else '', 'partitionList': PARTITION_DECLARED_LIST, 'partitionDefault': PARTITION_DEFAULT}

    def value(self, key: str) -> Any:
        return self.get()['value'].get(key)

    def declare_write(self) -> None:
        """the declaration of the tool written into the object, when it changed"""
        from dmt.core.workspace_object import text_of
        writer = self.writer()
        key = f'declare.{declare_read().get("app") or "app"}'
        text = text_of(declare_read(), 'yaml')
        if writer.obj.record_of(key):
            writer.asset_update(key, text, note='declared by the tool')
        else:
            from dmt.schema.frontend_object_write import partition_ensure
            partition_ensure(writer.obj, 'shared')
            writer.asset_create(KIND_DECLARE, key, text, lang='yaml', name='Keys of db-migration-tool', path_list=[f'/declare/{key[len("declare."):]}'],
                                partition='shared', group_path='declare', note='declared by the tool')
        self._reread(writer)

    def _layer_write(self, key: str, partition: str, data: dict) -> None:
        from dmt.core.workspace_object import text_of
        from dmt.schema.frontend_object_write import partition_ensure
        writer = self.writer()
        text = text_of(data, 'yaml')
        if writer.obj.record_of(key):
            writer.asset_update(key, text, note='changed')
        else:
            partition_ensure(writer.obj, partition)
            name = key.split('.', 1)[-1]
            writer.asset_create(KIND_LAYER, key, text, lang='yaml', name=data.get('label') or name, path_list=[f'/layer/{partition}/{name}'],
                                partition=partition, group_path='layer', note='made')
        self._reread(writer)

    def layer_create(self, partition: str, label: str = '', order: float = 0, name: str = '') -> dict:
        if partition not in PARTITION_DECLARED_LIST:
            raise invalid(f'a config layer lies in one of the partitions {PARTITION_DECLARED_LIST}')
        from dmt.util.ids import slug_from
        name = slug_from(name or label or 'main', 'main')
        key = f'{partition}.{name}'
        if self.obj and self.obj.record_of(key):
            raise invalid(f'the layer {key} exists already')
        self._layer_write(key, partition, {'label': label or name.capitalize(), 'order': order, 'value': {}})
        self.declare_write()
        return self.get()

    def layer_update(self, layer: str, label: Optional[str] = None, order: Optional[float] = None, is_disabled: Optional[bool] = None) -> dict:
        found = next((one for one in self.layer_list() if one['key'] == layer), None)
        if not found:
            raise not_found(f'no config layer {layer}')
        data = {'label': found['label'] if label is None else label, 'order': found['order'] if order is None else order,
                'isDisabled': found['isDisabled'] if is_disabled is None else bool(is_disabled), 'value': found['value']}
        if not data['isDisabled']:
            data.pop('isDisabled')
        self._layer_write(layer, found['partition'], data)
        return self.get()

    def set(self, key: str, value: Any, layer: Optional[str] = None) -> dict:
        declare = next((one for one in self.declare_list() if one['key'] == key), None)
        if not declare:
            raise invalid(f'{key} is not a key of the config')
        if value is not None:
            kind = value_check(declare, value)
            if kind:
                raise invalid(f'{key} is a {declare["type"]}' + (f' from {declare.get("min")} to {declare.get("max")}' if kind == 'range' else '') + f': {value!r} is not one')
        stack = self.get()
        layer_list = stack['layerList']
        if layer:
            target = next((one for one in layer_list if one['key'] == layer), None)
            if not target:
                raise not_found(f'no config layer {layer}')
        else:
            # the top-most enabled layer of the default partition; made when there is none
            target = next((one for one in reversed(layer_list) if one['partition'] == PARTITION_DEFAULT and not one['isDisabled']), None)
            if not target:
                self._layer_write(f'{PARTITION_DEFAULT}.main', PARTITION_DEFAULT, {'label': 'Local', 'order': 0, 'value': {}})
                self.declare_write()
                target = {'key': f'{PARTITION_DEFAULT}.main', 'partition': PARTITION_DEFAULT, 'label': 'Local', 'order': 0, 'isDisabled': False, 'value': {}}
        data = {'label': target['label'], 'order': target['order'], 'value': value_set(target['value'], key, value)}
        if target['isDisabled']:
            data['isDisabled'] = True
        self._layer_write(target['key'], target['partition'], data)
        return self.get()


def config_value(project, key: str) -> Any:
    return AppConfig(project).value(key)
