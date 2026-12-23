"""Packs of the main mode (doc/dmt_impl_pack.md): Migration and the Migration check hand on their resources
(a connection, a pool, a database with what was read of it, a scope, a migration plan, a migration check
plan, a diagram, a report) as packs, prepared and read in the same two panels as Migration check input's.

    main_tool_list(tool_list)        the tools of the main mode named (a build may hold some of them)
    main_tree(project, tool_list)    what the workspace holds, as the tree a pack is prepared from: a folder a
                                     kind (scopes: a folder a holder), each resource with what it names
    main_pack_build(…)               exactly the resources listed, in their order, each under the name given:
                                     { data, manifest, entryList, missingList }
    main_yaml_build(…)               the same resources, each as a YAML file of its own instead of a pack
                                     (dmt/pack/pack_yaml.py): { builtList, missingList }
    main_describe(…)                 what a pack holds, each entry said against the workspace, and its
                                     integrity (a pack of the input tool, or a resource file of a version
                                     before, read the same)
    main_import(…)                   what is picked taken in: a resource here is never replaced (one here and
                                     different is taken in beside it); a scope into the holder named, else
                                     the one that held it

Only resource entries are the main mode's: a resource of the input tool, a thing of a plugin a pack carries
is said, with where it is taken (Migration check input; the Migration check's From an input pack…).
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from dmt.core.error import invalid
from dmt.file.file_kind import FILE_KIND, TOOL_CHECK, TOOL_MIGRATION, TOOL_SQL2FETCHXML
from dmt.pack.pack_container import EXTENSION
from dmt.pack.pack_entry import (RESOURCE_LABEL_MANY, RESOURCE_ORDERED_SET, RESOURCE_SHOWN_ORDER, TYPE_INPUT, TYPE_PLUGIN, TYPE_RESOURCE, _count, _example, _resource_need,
                                 _resource_record_list, _resource_text, entry_id, resource_entry_import, resource_file_build, resource_kind_list)

MAIN_TOOL_LIST = [TOOL_MIGRATION, TOOL_CHECK, TOOL_SQL2FETCHXML]
MANIFEST_HEADER = ('A pack of db-migration-tool (doc/dmt_impl_pack.md): resources of Migration and the Migration check, each\n'
                   'its resource file beside this one (resource/{kind}/{key}), in the order of entryList.')
INPUT_WHY = 'a resource of Migration check input: take it in there (a plan or an action also from the page of the plans: From an input pack…)'


def main_tool_list(tool_list: Optional[List[str]] = None) -> List[str]:
    """the tools of the main mode named, those of a build (the app says which it holds); all of them without"""
    if not tool_list:
        return list(MAIN_TOOL_LIST)
    out = [str(one) for one in tool_list if str(one) in MAIN_TOOL_LIST]
    if not out:
        raise invalid(f'the main mode holds the tools {", ".join(MAIN_TOOL_LIST)}, none of {", ".join(map(str, tool_list))}')
    return out


def _shown_order(kind: str) -> int:
    return RESOURCE_SHOWN_ORDER.index(kind) if kind in RESOURCE_SHOWN_ORDER else len(RESOURCE_SHOWN_ORDER)


def _record_list(project, kind: str) -> List[dict]:
    """the resources of a kind, each { id, name, … }: the base ones as their own store lists them (in the
    order a person gave them), the others as the workspace holds them (a report: those read from files)"""
    if kind in ('connection', 'pool', 'database'):
        return _resource_record_list(project, kind)
    out = []
    for record in project.workspace.records(kind):
        if '.' in record['key']:
            continue
        out.append({'id': record['key'], 'name': record.get('name') or record['key'], 'isExample': project.workspace.is_example(record['key']),
                    'timeUpdated': record.get('time')})
    return sorted(out, key=lambda one: (str(one['name']).lower(), one['id']))


def _need_of(project, kind: str, one: dict) -> List[str]:
    """what a resource names outside itself, as entries (a plan its databases, a pool its connections and its
    database): chosen, it may take them with it"""
    if kind in ('connection', 'pool', 'database'):
        return _resource_need(kind, one)
    from dmt.core.isolation import references_of
    try:
        ref_list = references_of(kind, project.workspace.data_copy(one['id']))
    except Exception:
        return []
    out = []
    for ref_kind, value in ref_list:
        if ref_kind != 'key':
            continue
        key = value.split('.', 1)[0]
        record = project.workspace.record(key) or {}
        if key != one['id'] and record.get('kind') in FILE_KIND:
            out.append(entry_id(TYPE_RESOURCE, record['kind'], key))
    return list(dict.fromkeys(out))


def _holder_list(project, kind_list: List[str]) -> List[tuple]:
    """[(holder { id, name, kind, isExample }, its scopes)] of the databases and plans holding some"""
    from dmt.scope.scope_store import ScopeStore
    out = []
    for holder_kind in kind_list:
        for one in _record_list(project, holder_kind):
            try:
                scope_list = ScopeStore(project, one['id']).list()
            except Exception:
                scope_list = []
            if scope_list:
                out.append(({**one, 'kind': holder_kind}, scope_list))
    return out


def main_tree(project, tool_list: Optional[List[str]] = None) -> dict:
    """What the main mode holds, as the tree a pack is prepared from: { itemList: [{ id, parentId, name,
    isFolder?, type, kind, key, text, nodeKind, path, needList, isExample?, holder? }] }, a kind a folder in
    the order of the side panel, a scope under a folder of what holds it"""
    tools = main_tool_list(tool_list)
    kind_list = sorted(resource_kind_list(tools, is_read_only_taken=True), key=_shown_order)
    item_list: List[dict] = []
    for kind in kind_list:
        declared = FILE_KIND[kind]
        folder = f'{TYPE_RESOURCE}:{kind}'
        label_many = RESOURCE_LABEL_MANY.get(kind, declared['label'])
        if declared.get('heldUnder'):
            holder_kind_list = [one for one in declared['holderKindList'] if one in kind_list]
            held_list = _holder_list(project, holder_kind_list)
            item_list.append({'id': folder, 'parentId': None, 'isFolder': True, 'name': 'Scopes' if kind == 'scope' else label_many, 'nodeKind': kind,
                              'text': str(sum(len(one[1]) for one in held_list))})
            for holder, scope_list in held_list:
                holder_folder = f'{folder}@{holder["id"]}'
                holder_path = f'{FILE_KIND[holder["kind"]]["pathPrefix"]}{holder["id"]}'
                item_list.append({'id': holder_folder, 'parentId': folder, 'isFolder': True, 'name': holder.get('name') or holder['id'], 'nodeKind': holder['kind'],
                                  'text': str(len(scope_list)), 'path': holder_path, **_example(holder)})
                for scope in scope_list:
                    key = f'{holder["id"]}{declared["heldUnder"]}{scope["id"]}'
                    item_list.append({'id': entry_id(TYPE_RESOURCE, kind, key), 'parentId': holder_folder, 'type': TYPE_RESOURCE, 'kind': kind, 'key': key,
                                      'name': scope.get('name') or scope['id'], 'text': _count(len(scope.get('itemList') or []), 'table' if scope.get('type') == 'table' else 'option set'),
                                      'nodeKind': kind, 'path': f'{holder_path}{declared["pathPart"]}{scope["id"]}', 'namedList': [], 'needList': [], 'missingList': [],
                                      'holder': holder['id'], 'holderName': holder.get('name') or holder['id'], **_example(holder)})
            continue
        record_list = _record_list(project, kind)
        item_list.append({'id': folder, 'parentId': None, 'isFolder': True, 'name': label_many, 'nodeKind': kind, 'path': declared['pathPrefix'].rstrip('/'), 'text': str(len(record_list))})
        for one in record_list:
            item_list.append({'id': entry_id(TYPE_RESOURCE, kind, one['id']), 'parentId': folder, 'type': TYPE_RESOURCE, 'kind': kind, 'key': one['id'], 'name': one.get('name') or one['id'],
                              'text': _resource_text(kind, one), 'nodeKind': kind, 'path': f'{declared["pathPrefix"]}{one["id"]}', 'namedList': [], 'needList': _need_of(project, kind, one),
                              'missingList': [], 'isOrdered': kind in RESOURCE_ORDERED_SET, **_example(one)})
    here = {one['id'] for one in item_list}
    for one in item_list:
        if 'needList' in one:
            one['needList'] = [each for each in one['needList'] if each in here and each != one['id']]
    return {'itemList': item_list}


def _ref_check(ref: Any) -> tuple:
    """(kind, key) of a resource entry named { type?, kind, id } or 'resource:{kind}:{key}'"""
    if isinstance(ref, str):
        part = ref.split(':', 2)
        if len(part) != 3:
            raise invalid(f'{ref!r} names no entry: an entry is resource:{{kind}}:{{key}}')
        ref = {'type': part[0], 'kind': part[1], 'id': part[2]}
    if not isinstance(ref, dict) or str(ref.get('type') or TYPE_RESOURCE) != TYPE_RESOURCE:
        raise invalid('a pack of the main mode holds resources: an entry is { type: resource, kind, id }')
    kind, key = str(ref.get('kind') or ''), str(ref.get('id') or '')
    if kind not in FILE_KIND or not key or '/' in key or '\\' in key or key.startswith('.'):
        raise invalid(f'{kind or "nothing"}:{key or "nothing"} names no resource')
    return kind, key


def _pick_id(one: Any) -> str:
    """the id of an entry picked: as a text already, or { type?, kind, id } (a resource without a type)"""
    if isinstance(one, str):
        return one
    if isinstance(one, dict):
        return entry_id(str(one.get('type') or TYPE_RESOURCE), str(one.get('kind') or ''), str(one.get('id') or ''))
    raise invalid('an entry picked is { type, kind, id }, or its id as a text')


def _main_entry_build(project, entry_list: List[dict], tools: List[str], include_secret: bool, container: Optional[str] = None) -> List[dict]:
    """the resources listed, each built as its resource file, in their order and once each: [{ type, kind, id,
    name, file, data (bytes), fileName? (the name asked for it as a file of its own) }]. container: the one
    every file is written in, else each kind's own"""
    seen, built_list = set(), []
    for one in entry_list or []:
        kind, key = _ref_check(one)
        if (kind, key) in seen:
            continue
        seen.add((kind, key))
        built = resource_file_build(project, kind, key, str((one.get('name') if isinstance(one, dict) else '') or '').strip(), tools, is_read_only_taken=True, include_secret=include_secret,
                                    container=container)
        said = {'type': TYPE_RESOURCE, 'kind': kind, 'id': key, 'name': built['name'], 'file': built['file'], 'data': built['data']}
        if isinstance(one, dict) and one.get('fileName') is not None:
            said['fileName'] = one['fileName']
        built_list.append(said)
    return built_list


def _main_missing(project, listed: List[dict], tools: List[str]) -> List[dict]:
    """what the resources listed name that is not among them (isHere: the workspace has it)"""
    chosen = {entry_id(TYPE_RESOURCE, one['kind'], one['id']) for one in listed}
    tree = {one['id']: one for one in main_tree(project, tools)['itemList']}
    missing, said = [], set()
    for one in listed:
        for need in (tree.get(entry_id(TYPE_RESOURCE, one['kind'], one['id'])) or {}).get('needList') or []:
            if need in chosen or need in said:
                continue
            said.add(need)
            missing.append({'id': need, 'name': (tree.get(need) or {}).get('name') or need, 'isHere': need in tree, 'by': {'kind': one['kind'], 'id': one['id'], 'name': one['name']}})
    return missing


def main_pack_build(project, entry_list: List[dict], name: str = '', description: str = '', is_locked: bool = False, tool_list: Optional[List[str]] = None,
                    include_secret: bool = True) -> dict:
    """A pack of exactly the resources listed, in their order, each under the name given for the pack ([{ type?,
    kind, id, name? }]): { data, manifest, entryList, missingList }. missingList: what they name that the pack
    lacks (isHere: the workspace has it), said; the pack is written all the same"""
    from dmt.check_input.input_pack import pack_bytes
    tools = main_tool_list(tool_list)
    built_list = _main_entry_build(project, entry_list, tools, include_secret)
    listed = [{key: one[key] for key in ('type', 'kind', 'id', 'name', 'file')} for one in built_list]
    if not listed:
        raise invalid('a pack holds at least one thing: choose what goes into it')
    data, manifest = pack_bytes([], name, description, [{'file': one['file'], 'data': one['data']} for one in built_list], listed, is_locked)
    return {'data': data, 'manifest': manifest, 'entryList': listed, 'missingList': _main_missing(project, listed, tools)}


def main_yaml_build(project, entry_list: List[dict], tool_list: Optional[List[str]] = None, include_secret: bool = True) -> dict:
    """Exactly the resources listed, each as a YAML file of its own instead of a pack (dmt/pack/pack_yaml.py):
    its resource file, every item inline, whatever its kind, under the name given ([{ type?, kind, id, name?,
    fileName? }]): { builtList: [{ type, kind, id, name, fileName?, data }], missingList }. A report carrying
    the files of its run is refused: a YAML file holds none"""
    from dmt.pack.pack_yaml import YAML_CONTAINER
    tools = main_tool_list(tool_list)
    built_list = _main_entry_build(project, entry_list, tools, include_secret, YAML_CONTAINER)
    if not built_list:
        raise invalid('at least one thing is written: choose what')
    return {'builtList': built_list, 'missingList': _main_missing(project, built_list, tools)}


def main_pack_read(data: bytes, file_name: str = '') -> dict:
    from dmt.check_input.input_pack import pack_read
    return pack_read(data, file_name)


def main_describe(project, data: bytes, file_name: str = '', tool_list: Optional[List[str]] = None, holder: str = '') -> dict:
    """what a pack holds against the workspace of the main mode (check-input/pack/inspect says the same of
    the input workspace): { fileName, manifest, integrity, entryList: [{ id, type, kind, key, name, state?,
    nameHere?, why? }], refusedList, noteList, isLegacy, isResourceFile }"""
    from dmt.check_input.input_pack import pack_describe
    tools = main_tool_list(tool_list)
    out = pack_describe(main_pack_read(data, file_name), project=project, tool=tools, is_read_only_taken=True, holder=holder)
    for one in out['entryList']:
        if one.get('type') == TYPE_INPUT:
            one.update({'state': 'new', 'why': INPUT_WHY})
    return out


def main_import(project, data: bytes, file_name: str = '', pick_list: Optional[List[Any]] = None, name_by: Optional[Dict[str, str]] = None, holder: str = '',
                tool_list: Optional[List[str]] = None) -> dict:
    """What is picked of a pack taken into the workspace of the main mode: { importedList: [{ entryId, type, kind,
    id, name, state, idBefore?, path? }], noteList, refusedList, count }. A resource here is never replaced: one here
    and different is taken in beside it under a key of its own (what the others name of it follows); a scope
    into holder, else into what held it in the pack"""
    tools = main_tool_list(tool_list)
    pack = main_pack_read(data, file_name)
    name_by = {str(key): str(value).strip() for key, value in (name_by or {}).items() if str(value or '').strip()}
    picked = None if pick_list is None else [_pick_id(one) for one in pick_list]
    note_list = list(pack['noteList'])
    carried = [one for one in pack.get('carriedList') or [] if picked is None or one['id'] in picked]
    for one in carried:
        if one['type'] == TYPE_PLUGIN:
            note_list.append(f'{one["name"]} is a thing of a plugin: the tools of the main mode hold no plugin, so it is left')
    if picked is not None:
        for one in pack['resourceList']:
            if entry_id(TYPE_INPUT, one['kind'], one['id']) in picked:
                note_list.append(f'{one.get("name") or one["id"]} is {INPUT_WHY}')
    resource_list = [one for one in carried if one['type'] == TYPE_RESOURCE]
    if not resource_list:
        raise invalid('nothing of the pack the main mode takes was chosen')
    imported, _key_after = resource_entry_import(project, resource_list, tools, 'copy', name_by, note_list, is_read_only_taken=True, holder=holder, file_name=file_name)
    order = picked if picked is not None else (pack.get('entryOrder') or [])
    by_id = {one['entryId']: one for one in imported}
    out = [by_id[one] for one in order if one in by_id] + [one for key, one in by_id.items() if key not in order]
    return {'importedList': out, 'refusedList': pack['refusedList'], 'noteList': note_list, 'integrity': pack.get('integrity') or {'isLocked': False},
            'count': {state: sum(1 for one in out if one['state'] == state) for state in ('added', 'replaced', 'copied', 'same', 'skipped', 'extended')}}


def pack_file_name(name: str, entry_list: List[dict]) -> str:
    """the name a pack is written under when none is given: its own, else its only thing's"""
    import re
    said = name or (entry_list[0].get('name') if len(entry_list) == 1 else '')
    text = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', '-', str(said or '')).strip(' .-')
    return f'{text[:100] or "pack"}{EXTENSION}'
