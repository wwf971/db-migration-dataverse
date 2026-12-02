"""Diagrams (doc/dmt_core_diagram.md): explanations drawn with the card diagram framework, held or
imported, attached to any resource. Items of the workspace object:

    diagram           {id}   { name, description, attachList: [path], format, data, import?, rank? }
    diagram-source    {id}   { name, kind: doc-page | file, path, status, timeChecked, rank? }

rank: where it stands among the diagrams (the sources) of its data folder, as a person put them in order
(diagram_move, source_move: dmt/core/resource_order.py); none until it is first moved, written in place.

An imported diagram keeps the last content it took as its data, so it is drawn whatever became of its
source; looking at it checks the source (found, changed, missing, not-found) without changing it.
"""
from __future__ import annotations

import os
import re
from typing import Any, Dict, List, Optional, Tuple

import yaml

from dmt.core.error import invalid, not_found
from dmt.core.isolation import folder_for, references_of
from dmt.core.resource import folder_describe
from dmt.core.resource_order import order_move, order_sorted
from dmt.util.fileio import hash_data, text_read
from dmt.util.ids import id_new, name_default, time_now

KIND_DIAGRAM = 'diagram'
KIND_SOURCE = 'diagram-source'
FORMAT_LIST = ['card-diagram', 'card-diagram-switch', 'card-diagram-animation', 'migration-scenes']
FORMAT_BY_COMP = {'CardDiagram': 'card-diagram', 'DiagramER': 'card-diagram', 'CardDiagramSwitch': 'card-diagram-switch',
                  'DiagramERSwitch': 'card-diagram-switch', 'CardDiagramAnimation': 'card-diagram-animation'}
MIGRATION_TYPE_SET = {'db-migration.project', 'db-migration.project-real'}
SOURCE_KIND_LIST = ['doc-page', 'file']
STATUS_LIST = ['found', 'changed', 'missing', 'not-found']
_BLOCK_HEAD = re.compile(r'^\s*<!--\s*renderComp=([A-Za-z0-9_]+)(?:,([^>]*?))?\s*-->\s*$')
_FENCE = re.compile(r'^\s*(```+|~~~+)')


def _param_of(text: str) -> Dict[str, str]:
    out = {}
    for part in (text or '').split(','):
        if '=' in part:
            key, value = part.split('=', 1)
            out[key.strip()] = value.strip()
    return out


# ---------- what a source offers

def source_path_resolve(project, path: str) -> str:
    """a path relative to the folder of the workspace, or absolute (~ allowed)"""
    path = os.path.expanduser(str(path or '').strip())
    return os.path.normpath(path if os.path.isabs(path) else os.path.join(project.root, path))


def doc_block_list(doc_dir: str) -> List[dict]:
    """every block of a document of the doc page whose component draws a card diagram:
    { locator: { document, block, title? }, format, label, text }"""
    out = []
    for root, dirs, files in os.walk(doc_dir):
        dirs[:] = sorted(one for one in dirs if not one.startswith('.') and one != 'node_modules')
        for name in sorted(files):
            if not name.endswith('.md'):
                continue
            file = os.path.join(root, name)
            document = os.path.relpath(file, doc_dir).replace(os.sep, '/')
            out.extend(_document_block_list(document, text_read(file)))
    return out


def _document_block_list(document: str, text: str) -> List[dict]:
    out = []
    line_list = text.split('\n')
    index, block = 0, 0
    while index < len(line_list):
        head = _BLOCK_HEAD.match(line_list[index])
        if not head or head.group(1) not in FORMAT_BY_COMP:
            index += 1
            continue
        comp, param = head.group(1), _param_of(head.group(2) or '')
        start = index + 1
        while start < len(line_list) and not line_list[start].strip():
            start += 1
        fence = _FENCE.match(line_list[start]) if start < len(line_list) else None
        if not fence:
            index += 1
            continue
        end = start + 1
        while end < len(line_list) and not line_list[end].strip().startswith(fence.group(1)):
            end += 1
        body = '\n'.join(line_list[start + 1:end])
        title = param.get('title') or ''
        out.append({'locator': {'document': document, 'block': block, **({'title': title} if title else {})}, 'format': FORMAT_BY_COMP[comp],
                    'label': f'{document} · {title or comp + " " + str(block + 1)}', 'comp': comp, 'text': body})
        block += 1
        index = end + 1
    return out


def doc_object_list(doc_dir: str) -> List[dict]:
    """the migration objects of cloud-dev-vis in the doc page, per category of their items"""
    from dmt.schema.frontend_object import FrontendObject, object_list
    out = []
    for one in object_list(doc_dir):
        if one['type'] not in MIGRATION_TYPE_SET:
            continue
        try:
            obj = FrontendObject(doc_dir, one['id'])
            item_list = obj.item_list()
        except Exception:
            continue
        category_set = sorted({(item.get('path') or '').strip('/').split('/')[0] for item in item_list if item.get('path')} - {''})
        for category in category_set or ['']:
            out.append({'locator': {'object': obj.ref, **({'category': category} if category else {})}, 'format': 'migration-scenes',
                        'label': f'{obj.name} · {category or "all"}', 'objectName': obj.name})
    return out


def source_offer(project, source: dict) -> Tuple[str, List[dict]]:
    """(status, candidates) of a source as it is now"""
    path = source_path_resolve(project, source.get('path'))
    if source.get('kind') == 'file':
        if not os.path.isfile(path):
            return 'missing', []
        return 'found', [{'locator': {'file': os.path.basename(path)}, 'format': _file_format(path), 'label': os.path.basename(path)}]
    if not os.path.isdir(path):
        return 'missing', []
    return 'found', doc_block_list(path) + doc_object_list(path)


def _file_format(path: str) -> str:
    try:
        data = yaml.safe_load(text_read(path)) or {}
    except Exception:
        return 'card-diagram'
    if isinstance(data, dict) and data.get('sceneList'):
        return 'card-diagram-switch'
    if isinstance(data, dict) and data.get('stateList'):
        return 'card-diagram-animation'
    return 'card-diagram'


def _locator_same(a: dict, b: dict) -> bool:
    if 'object' in a or 'object' in b:
        return a.get('object') == b.get('object') and (a.get('category') or '') == (b.get('category') or '')
    if 'file' in a or 'file' in b:
        return a.get('file') == b.get('file')
    return a.get('document') == b.get('document') and a.get('block') == b.get('block')


def locate(project, source: dict, locator: dict) -> Tuple[str, Optional[dict]]:
    """(status, { format, data }) of what a locator names in a source now: a block found again by its
    title when the blocks moved"""
    status, offer = source_offer(project, source)
    if status == 'missing':
        return 'missing', None
    found = None
    if locator.get('title') and locator.get('document'):
        found = next((one for one in offer if one['locator'].get('document') == locator['document'] and one['locator'].get('title') == locator['title']), None)
    found = found or next((one for one in offer if _locator_same(one['locator'], locator)), None)
    if not found:
        return 'not-found', None
    return 'found', {'format': found['format'], 'data': _content_of(project, source, found)}


def _content_of(project, source: dict, found: dict) -> Any:
    path = source_path_resolve(project, source.get('path'))
    if found['format'] == 'migration-scenes':
        from dmt.schema.frontend_object import FrontendObject
        obj = FrontendObject(path, found['locator']['object'])
        category = found['locator'].get('category') or ''
        item_list = [{'key': item['key'], 'kind': item['kind'], 'path': item.get('path') or '', 'name': item.get('name') or '', 'data': item.get('data')}
                     for item in obj.item_list() if item.get('status') == 'found' and (not category or (item.get('path') or '').strip('/').split('/')[0] == category)]
        return {'category': category, 'object': obj.ref, 'objectName': obj.name, 'itemList': item_list}
    text = text_read(path) if source.get('kind') == 'file' else found['text']
    try:
        data = yaml.safe_load(text) or {}
    except yaml.YAMLError as error:
        raise invalid(f'the diagram at {found["label"]} is no yaml: {error}')
    return data


# ---------- the resource

def _check_format(fmt: str, data: Any) -> None:
    if fmt not in FORMAT_LIST:
        raise invalid(f'a diagram is one of {FORMAT_LIST}')
    if not isinstance(data, dict):
        raise invalid('the data of a diagram is a mapping')
    if fmt == 'card-diagram' and not isinstance(data.get('nodes'), list):
        raise invalid('a card diagram has nodes')
    if fmt == 'card-diagram-switch' and not isinstance(data.get('sceneList'), list):
        raise invalid('scenes of the flexible switch have a sceneList')
    if fmt == 'card-diagram-animation' and not isinstance(data.get('diagram'), dict):
        raise invalid('an animation has a diagram and its states')


class Diagram:
    def __init__(self, project, did: str):
        self.project = project
        self.id = did
        record = project.workspace.record(did)
        if not record or record.get('kind') != KIND_DIAGRAM:
            raise not_found(f'no diagram {did}')
        self.partition = record.get('partition') or 'real'
        self.data = dict(project.workspace.data(did) or {})

    def write(self, note: str = 'changed') -> None:
        self.project.workspace.put(KIND_DIAGRAM, self.id, self.data, name=self.data.get('name') or self.id, path_list=[f'/diagram/{self.id}'], note=note)

    def describe(self, is_detailed: bool = False, is_checked: bool = False) -> dict:
        out = {'id': self.id, 'name': self.data.get('name') or self.id, 'description': self.data.get('description') or '',
               'format': self.data.get('format'), 'attachList': list(self.data.get('attachList') or []), **folder_describe(self.partition),
               'origin': 'import' if self.data.get('import') else 'held', 'rank': self.data.get('rank') or ''}
        imported = self.data.get('import')
        if imported:
            source = source_get(self.project, imported.get('source'))
            out['import'] = {**imported, 'sourceName': (source or {}).get('name'), 'sourcePath': (source or {}).get('path')}
            if is_checked:
                out['import']['status'] = self.check(source)
        if is_detailed:
            out['data'] = self.data.get('data')
            out['versionList'] = self.project.workspace.version_list(self.id)
        return out

    def check(self, source: Optional[dict] = None) -> str:
        """the state of an import, looked at now without taking anything"""
        imported = self.data.get('import') or {}
        source = source or source_get(self.project, imported.get('source'))
        if not source:
            return 'missing'
        status, content = locate(self.project, source, imported.get('locator') or {})
        if status != 'found':
            return status
        return 'found' if hash_data(content['data']) == imported.get('hash') else 'changed'


def _record_sorted(project, kind: str) -> List[dict]:
    """the records of a kind in the order a person gave them: by data folder, by rank, those never moved
    after them in the order they were made"""
    workspace = project.workspace
    return order_sorted([{**record, 'id': record['key'], 'rank': (workspace.data(record['key']) or {}).get('rank') or ''} for record in workspace.records(kind)])


def _move(project, kind: str, rid: str, before: str, after: str, word: str) -> dict:
    """a diagram, or a source, put right before one (before), right after one (after), or last, among those
    of its data folder: its rank, written in place (no version of it), and the first time those it passes"""
    workspace = project.workspace
    written = order_move(_record_sorted(project, kind), rid, before, after, word)
    for one, rank in written.items():
        record = workspace.record(one)
        workspace.put(kind, one, {**(workspace.data_copy(one) or {}), 'rank': rank}, name=record.get('name') or one, path_list=list(record.get('pathList') or []),
                      note='put in order', mode='in-place')
    return {'id': rid, 'rank': (workspace.data(rid) or {}).get('rank') or '', 'rankById': written}


def diagram_move(project, did: str, before: str = '', after: str = '') -> dict:
    return _move(project, KIND_DIAGRAM, did, before, after, 'diagram')


def source_move(project, sid: str, before: str = '', after: str = '') -> dict:
    return _move(project, KIND_SOURCE, sid, before, after, 'diagram source')


def diagram_list(project, path: Optional[str] = None) -> List[dict]:
    """the diagrams in the order a person gave them (diagram_move); with path, those attached to it"""
    out = []
    for record in _record_sorted(project, KIND_DIAGRAM):
        try:
            one = Diagram(project, record['key']).describe()
        except Exception as error:
            one = {'id': record['key'], 'name': record.get('name') or record['key'], 'problem': str(error), 'attachList': [], 'rank': record['rank'], **folder_describe(record.get('partition'))}
        if path is None or path in one.get('attachList') or []:
            out.append(one)
    return out


def diagram_create(project, name: str = '', fmt: str = 'card-diagram', data: Any = None, attach_list: Optional[List[str]] = None, description: str = '',
                   imported: Optional[dict] = None) -> dict:
    """a diagram held, or imported (imported: where from); it lies in the data folder of what it is
    attached to and imported from (an example's diagram explains the resources of its instance alone),
    else in your data"""
    data = data if data is not None else {'nodes': [], 'connections': []}
    _check_format(fmt, data)
    did = id_new()
    name = (name or '').strip() or name_default('Diagram', [one.get('name') for one in diagram_list(project)])
    body = {'name': name, 'description': description, 'attachList': list(dict.fromkeys(attach_list or [])), 'format': fmt, 'data': data,
            'timeCreated': time_now()}
    if imported:
        body['import'] = imported
    partition = folder_for(project, references_of(KIND_DIAGRAM, body), f'the diagram {name}')
    project.workspace.put(KIND_DIAGRAM, did, body, partition=partition, name=name, path_list=[f'/diagram/{did}'], note='made')
    return Diagram(project, did).describe(is_detailed=True)


def diagram_update(project, did: str, patch: dict) -> dict:
    one = Diagram(project, did)
    for key in ('name', 'description'):
        if patch.get(key) is not None:
            one.data[key] = str(patch[key])
    if patch.get('data') is not None:
        if one.data.get('import'):
            raise invalid('an imported diagram takes its data from its source: keep it as held first to change it here')
        _check_format(patch.get('format') or one.data.get('format'), patch['data'])
        one.data['data'] = patch['data']
        if patch.get('format'):
            one.data['format'] = patch['format']
    one.write()
    return one.describe(is_detailed=True)


def diagram_attach(project, did: str, path: str, is_attached: bool = True) -> dict:
    one = Diagram(project, did)
    path = '/' + '/'.join(part for part in str(path or '').split('/') if part)
    attach = [item for item in one.data.get('attachList') or [] if item != path]
    if is_attached:
        attach.append(path)
    one.data['attachList'] = attach
    one.write('attached' if is_attached else 'detached')
    return one.describe()


def diagram_remove(project, did: str) -> None:
    Diagram(project, did)
    project.workspace.remove(did)


# ---------- sources and imports

def source_get(project, sid: Optional[str]) -> Optional[dict]:
    if not sid:
        return None
    record = project.workspace.record(sid)
    if not record or record.get('kind') != KIND_SOURCE:
        return None
    return {'id': sid, **(project.workspace.data(sid) or {}), **folder_describe(record.get('partition'))}


def source_list(project) -> List[dict]:
    """the sources in the order a person gave them (source_move)"""
    out = []
    for record in _record_sorted(project, KIND_SOURCE):
        one = source_get(project, record['key'])
        path = source_path_resolve(project, one.get('path'))
        exists = os.path.isfile(path) if one.get('kind') == 'file' else os.path.isdir(path)
        out.append({**one, 'status': 'found' if exists else 'missing', 'pathResolved': path,
                    'diagramCount': sum(1 for d in diagram_list(project) if (d.get('import') or {}).get('source') == record['key'])})
    return out


def source_create(project, path: str, name: str = '') -> dict:
    """a source of diagrams; it lies in the data folder of the files it names (the documents of an
    example instance: its folder), else in your data"""
    resolved = source_path_resolve(project, path)
    kind = 'file' if os.path.isfile(resolved) else 'doc-page'
    sid = id_new()
    name = (name or '').strip() or os.path.basename(resolved.rstrip(os.sep)) or 'Source'
    body = {'name': name, 'kind': kind, 'path': path, 'timeCreated': time_now()}
    project.workspace.put(KIND_SOURCE, sid, body, partition=folder_for(project, references_of(KIND_SOURCE, body), f'the source {name}'),
                          name=name, path_list=[f'/diagram-source/{sid}'], note='made')
    return source_get(project, sid)


def source_update(project, sid: str, path: Optional[str] = None, name: Optional[str] = None) -> dict:
    one = source_get(project, sid)
    if not one:
        raise not_found(f'no diagram source {sid}')
    body = {key: value for key, value in one.items() if key not in ('id', 'partition')}
    if path is not None:
        body['path'] = path
        resolved = source_path_resolve(project, path)
        body['kind'] = 'file' if os.path.isfile(resolved) else 'doc-page'
    if name is not None:
        body['name'] = name
    project.workspace.put(KIND_SOURCE, sid, body, name=body.get('name') or sid, note='relinked' if path is not None else 'named')
    return source_get(project, sid)


def source_scan(project, sid: str) -> dict:
    one = source_get(project, sid)
    if not one:
        raise not_found(f'no diagram source {sid}')
    status, offer = source_offer(project, one)
    taken = [(d.get('import') or {}).get('locator') for d in diagram_list(project) if (d.get('import') or {}).get('source') == sid]
    candidate_list = [{key: value for key, value in found.items() if key != 'text'} for found in offer]
    for candidate in candidate_list:
        candidate['isImported'] = any(_locator_same(candidate['locator'], other or {}) for other in taken)
    return {'source': one, 'status': status, 'pathResolved': source_path_resolve(project, one.get('path')), 'candidateList': candidate_list}


def diagram_import(project, sid: str, locator_list: List[dict], attach_list: Optional[List[str]] = None) -> List[dict]:
    one = source_get(project, sid)
    if not one:
        raise not_found(f'no diagram source {sid}')
    status, offer = source_offer(project, one)
    if status == 'missing':
        raise invalid(f'the source {one.get("name")} is missing at {source_path_resolve(project, one.get("path"))}')
    out = []
    for locator in locator_list or []:
        found = next((candidate for candidate in offer if _locator_same(candidate['locator'], locator)), None)
        if not found:
            raise not_found(f'the source {one.get("name")} has nothing at {locator}')
        data = _content_of(project, one, found)
        out.append(diagram_create(project, found['label'], found['format'], data, attach_list,
                                  imported={'source': sid, 'locator': found['locator'], 'hash': hash_data(data), 'timeImported': time_now()}))
    return out


def diagram_import_refresh(project, did: str) -> dict:
    """the content of the source taken again: a new version when it changed"""
    one = Diagram(project, did)
    imported = dict(one.data.get('import') or {})
    if not imported:
        raise invalid('the diagram is held, not imported')
    source = source_get(project, imported.get('source'))
    if not source:
        raise not_found('the source of the diagram was removed: relink it to another source, or keep it as held')
    status, content = locate(project, source, imported.get('locator') or {})
    if status != 'found':
        raise invalid(f'the source has nothing there now ({status}): its last content stays')
    imported.update({'hash': hash_data(content['data']), 'timeImported': time_now()})
    one.data.update({'import': imported, 'data': content['data'], 'format': content['format']})
    one.write('taken again from its source')
    return one.describe(is_detailed=True, is_checked=True)


def diagram_import_locate(project, did: str, locator: dict, source: Optional[str] = None) -> dict:
    one = Diagram(project, did)
    imported = dict(one.data.get('import') or {})
    if not imported:
        raise invalid('the diagram is held, not imported')
    if source:
        imported['source'] = source
    imported['locator'] = locator
    one.data['import'] = imported
    one.write('located again')
    return diagram_import_refresh(project, did)


def diagram_import_drop(project, did: str) -> dict:
    """the import let go: the content taken last is the diagram's own from now on"""
    one = Diagram(project, did)
    one.data.pop('import', None)
    one.write('kept as held')
    return one.describe(is_detailed=True)
