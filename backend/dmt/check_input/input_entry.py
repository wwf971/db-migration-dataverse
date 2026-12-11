"""Everything the input workspace holds that a person makes, names, removes and hands on, said one way
(doc/chk_impl_input.md#entries): an **entry**. What a pack is prepared from, what a pack carries and what
the panel managing the workspace lists are the same entries, in one tree.

    type      kind                              id                  what it is as a file
    input     versioned-plan | plan | action | scope | choice-map
                                                its id              its file of the fixed format (input_format.py; a
                                                                    versioned plan: its history in it, input_version.py)
    resource  connection | pool | database | scope   its key        its resource file (dmt/file: dmt.resource/1)
    plugin    {plugin}.{what} (query.query)     its id              the file its plugin keeps of it (plugin_item.py)

An entry is named `{ type, kind, id }`, or by its id as a text, `{type}:{kind}:{id}`; one saying no type
is a resource of the input tool (input), as a pack named them before it carried anything else.

    source_tree(project)            the tree of what there is: the kinds as folders, the entries under them,
                                    each with what goes with it (namedList) and what it names otherwise (needList)
    resource_file_build(…)          a base resource written as the bytes of its resource file, under the name given
    resource_entry_read(…)          one read from a pack: its resource file checked
    resource_entry_state(…)         what it is to a workspace: new | same | differs, and why it cannot be taken
    resource_entry_import(…)        those picked taken into a workspace (the input one, or the tools': the
                                    Migration check reads the base resources of a pack too)
    plugin_entry_*                  the same for a thing of a plugin

The base resources are those the tool takes as files (FILE_KIND, its toolList); a kind of thing of a plugin
is one its plugin declares (PluginItemKind). Nothing here knows a kind by its name.
"""
from __future__ import annotations

import copy
from typing import Any, Dict, List, Optional, Tuple

from dmt.check_input.input_format import KIND_LABEL, KIND_LABEL_MANY, KIND_LIST, id_check, kind_check, name_shown, reference_list
from dmt.core.error import invalid

TYPE_INPUT = 'input'
TYPE_RESOURCE = 'resource'
TYPE_PLUGIN = 'plugin'
TYPE_LIST = [TYPE_INPUT, TYPE_RESOURCE, TYPE_PLUGIN]
TOOL_ID = 'check-input'
# a base resource is taken in before what names it: a pool names its connections and its database
RESOURCE_ORDER = ['connection', 'database', 'pool', 'scope']
RESOURCE_SHOWN_ORDER = ['connection', 'pool', 'database', 'scope']
RESOURCE_FOLDER = 'resource'
PLUGIN_FOLDER = 'plugin'
NODE_KIND = {'versioned-plan': 'input-versioned-plan', 'plan': 'input-plan', 'action': 'input-action', 'scope': 'input-scope', 'choice-map': 'input-choice-map'}
RESOURCE_LABEL_MANY = {'connection': 'Connections', 'pool': 'Connection pools', 'database': 'Databases', 'scope': 'Scopes of databases'}
# the kinds of base resource a person puts in order (their own api: {kind}/move)
RESOURCE_ORDERED_SET = {'connection', 'database'}


def entry_id(entry_type: str, kind: str, rid: str) -> str:
    return f'{entry_type}:{kind}:{rid}'


def ref_check(ref: Any) -> Tuple[str, str, str]:
    """(type, kind, id) of an entry named { type?, kind, id } or '{type}:{kind}:{id}'"""
    if isinstance(ref, str):
        part = ref.split(':', 2)
        if len(part) != 3:
            raise invalid(f'{ref!r} names no entry: an entry is {{type}}:{{kind}}:{{id}}')
        ref = {'type': part[0], 'kind': part[1], 'id': part[2]}
    if not isinstance(ref, dict):
        raise invalid('an entry is named { type, kind, id }')
    entry_type = str(ref.get('type') or TYPE_INPUT)
    if entry_type not in TYPE_LIST:
        raise invalid(f'an entry is one of {", ".join(TYPE_LIST)}, not {entry_type!r}')
    kind, rid = str(ref.get('kind') or ''), str(ref.get('id') or '')
    if entry_type == TYPE_INPUT:
        return entry_type, kind_check(kind), id_check(rid, 'the id of a resource')
    if not kind or not rid or ':' in kind or '/' in rid or '\\' in rid or rid.startswith('.'):
        raise invalid('an entry is named { type, kind, id }')
    if entry_type == TYPE_RESOURCE:
        resource_kind_check(kind)
    elif '.' not in kind:
        raise invalid(f'a thing of a plugin is of the kind {{plugin}}.{{what}}, not {kind!r}')
    return entry_type, kind, rid


# ---------- the base resources

def resource_kind_list(tool: str = TOOL_ID) -> List[str]:
    """the kinds of base resource a tool takes as files, in the order they are taken in"""
    from dmt.file.file_kind import FILE_KIND
    taken = [kind for kind, one in FILE_KIND.items() if tool in one['toolList'] and not one.get('isReadOnly')]
    return sorted(taken, key=lambda kind: RESOURCE_ORDER.index(kind) if kind in RESOURCE_ORDER else len(RESOURCE_ORDER))


def resource_kind_check(kind: str, tool: str = TOOL_ID) -> str:
    if kind not in resource_kind_list(tool):
        raise invalid(f'a {kind or "thing"} is no resource this tool hands on as a file: it hands on {", ".join(resource_kind_list(tool))}')
    return kind


def _resource_record_list(project, kind: str) -> List[dict]:
    """the resources of a kind as their own store lists them (in the order a person gave them)"""
    if kind == 'connection':
        from dmt.core.resource import ConnectionStore
        return ConnectionStore(project).list()
    if kind == 'database':
        from dmt.core.resource import DatabaseStore
        from dmt.schema.database_object import KIND_TABLE_LIST, DatabaseObject
        # with how many table names were listed of each: what its row says
        return [{**one, 'tableList': DatabaseObject(project, one['id']).name_list_summary(KIND_TABLE_LIST)} for one in DatabaseStore(project).list()]
    if kind == 'pool':
        from dmt.core.resource import PoolStore
        return PoolStore(project).list()
    return []


def _count(number: int, word: str) -> str:
    return f'{number} {word}{"" if number == 1 else "s"}'


def source_tree(project) -> dict:
    """What the input workspace holds, as the tree a pack is prepared from and the workspace is managed
    in: { itemList: [{ id, parentId, name, isFolder?, … }] }, a kind a folder, in the order of the side
    panel. A folder says what is made in it (make: { type, kind }); an entry says

        type, kind, key      what names it ({ type, kind, id: key }); id: its id as a text
        name, text           its name (isUnnamed: it has none of its own yet), a few words of what it holds
        nodeKind, path       its kind among the nodes of the app (its mark), its page
        namedList            the entries that go with it into a pack (the actions and scopes of a plan, the
                             mappings of an action): ids of entries here
        needList             what it names otherwise, found here (a pool its connections and its database, a
                             query its database): ids. missingList: what it names and is not here, in words
        errorCount, warningCount, problem   what it still lacks; a file that is not read
        isOrdered            a person puts it in order among those of its folder
        isExample            it is of an example instance
    """
    from dmt.check_input.input_pack import summary_text
    from dmt.check_input.input_problem import problem_count_of, problem_list_of
    from dmt.check_input.input_store import InputStore
    store = InputStore(project)
    item_list: List[dict] = []
    everything = store.everything()
    for kind in KIND_LIST:
        folder = f'{TYPE_INPUT}:{kind}'
        item_list.append({'id': folder, 'parentId': None, 'isFolder': True, 'name': KIND_LABEL_MANY[kind], 'nodeKind': NODE_KIND[kind], 'make': {'type': TYPE_INPUT, 'kind': kind},
                          'path': f'/check-input/{kind}', 'text': str(len(everything[kind]))})
        for one in everything[kind]:
            named, missing = [], []
            for ref_kind, ref_id, ref_name, _where in ([] if one.get('problem') else reference_list(one)):
                if store.find(ref_kind, ref_id):
                    named.append(entry_id(TYPE_INPUT, ref_kind, ref_id))
                else:
                    missing.append({'kind': ref_kind, 'id': ref_id, 'name': ref_name or ref_id})
            count = problem_count_of(problem_list_of(one, store.find))
            item_list.append({'id': entry_id(TYPE_INPUT, kind, one['id']), 'parentId': folder, 'type': TYPE_INPUT, 'kind': kind, 'key': one['id'], 'name': name_shown(one) or '',
                              'isUnnamed': not name_shown(one), 'text': summary_text(one), 'nodeKind': NODE_KIND[kind], 'path': f'/check-input/{kind}/{one["id"]}',
                              'namedList': list(dict.fromkeys(named)), 'needList': [], 'missingList': missing, 'errorCount': count['error'], 'warningCount': count['warning'],
                              'isOrdered': True, 'timeUpdated': one.get('timeUpdated'), **({'problem': one['problem']} if one.get('problem') else {}),
                              **({'isExample': True} if kind == 'versioned-plan' and project.workspace.is_example(one['id']) else {})})
    # in the order of the side panel (a pool stands with the connections it is made of), not the order they are taken in
    kind_list = sorted(resource_kind_list(), key=lambda kind: RESOURCE_SHOWN_ORDER.index(kind) if kind in RESOURCE_SHOWN_ORDER else len(RESOURCE_SHOWN_ORDER))
    database_list = _resource_record_list(project, 'database')
    for kind in kind_list:
        from dmt.file.file_kind import FILE_KIND
        declared = FILE_KIND[kind]
        folder = f'{TYPE_RESOURCE}:{kind}'
        if declared.get('heldUnder'):
            # held by a database here (a plan holds none in this workspace): a folder a database that has some
            held_list = _held_list(project, kind, database_list)
            item_list.append({'id': folder, 'parentId': None, 'isFolder': True, 'name': RESOURCE_LABEL_MANY.get(kind, declared['label']), 'nodeKind': kind, 'text': str(sum(len(one[1]) for one in held_list))})
            for database, scope_list in held_list:
                holder = f'{folder}@{database["id"]}'
                item_list.append({'id': holder, 'parentId': folder, 'isFolder': True, 'name': database.get('name') or database['id'], 'nodeKind': 'database', 'text': str(len(scope_list)),
                                  'path': f'/database/{database["id"]}', **_example(database)})
                for scope in scope_list:
                    key = f'{database["id"]}{declared["heldUnder"]}{scope["id"]}'
                    item_list.append({'id': entry_id(TYPE_RESOURCE, kind, key), 'parentId': holder, 'type': TYPE_RESOURCE, 'kind': kind, 'key': key, 'name': scope.get('name') or scope['id'],
                                      'text': _count(len(scope.get('itemList') or []), 'table' if scope.get('type') == 'table' else 'option set'), 'nodeKind': kind,
                                      'path': f'/database/{database["id"]}{declared["pathPart"]}{scope["id"]}', 'namedList': [], 'needList': [], 'missingList': [],
                                      'holder': database['id'], 'holderName': database.get('name') or database['id'], **_example(database)})
            continue
        record_list = _resource_record_list(project, kind)
        item_list.append({'id': folder, 'parentId': None, 'isFolder': True, 'name': RESOURCE_LABEL_MANY.get(kind, declared['label']), 'nodeKind': kind, 'make': {'type': TYPE_RESOURCE, 'kind': kind},
                          'path': declared['pathPrefix'].rstrip('/'), 'text': str(len(record_list))})
        for one in record_list:
            need = _resource_need(kind, one)
            item_list.append({'id': entry_id(TYPE_RESOURCE, kind, one['id']), 'parentId': folder, 'type': TYPE_RESOURCE, 'kind': kind, 'key': one['id'], 'name': one.get('name') or one['id'],
                              'text': _resource_text(kind, one), 'nodeKind': kind, 'path': f'{declared["pathPrefix"]}{one["id"]}', 'namedList': [], 'needList': need, 'missingList': [],
                              'isOrdered': kind in RESOURCE_ORDERED_SET, **_example(one)})
    item_list.extend(_plugin_tree(project))
    # what is needed and not here is left out of needList: only entries of the tree are named
    here = {one['id'] for one in item_list}
    for one in item_list:
        if 'needList' in one:
            one['needList'] = [each for each in one['needList'] if each in here and each != one['id']]
    return {'itemList': item_list}


def _example(record: dict) -> dict:
    return {'isExample': True} if record.get('isExample') else {}


def _resource_text(kind: str, one: dict) -> str:
    if kind == 'connection':
        return str(one.get('method') or '')
    if kind == 'pool':
        return _count(len(one.get('connectionList') or []), 'connection')
    if kind == 'database':
        listed = (one.get('tableList') or {})
        return _count(int(listed.get('count') or 0), 'table') if listed.get('time') else 'schema not read'
    return ''


def _resource_need(kind: str, one: dict) -> List[str]:
    if kind == 'pool':
        return [entry_id(TYPE_RESOURCE, 'database', str(one.get('database') or ''))] + [entry_id(TYPE_RESOURCE, 'connection', str(each)) for each in one.get('connectionList') or []]
    # a database names its connections too, and is taken in without them: its file carries what was read of
    # it, which is all a table is found by. So they are no need of it
    return []


def _held_list(project, kind: str, database_list: List[dict]) -> List[Tuple[dict, List[dict]]]:
    """[(database, its scopes)] of the databases holding some"""
    from dmt.scope.scope_store import ScopeStore
    out = []
    for database in database_list:
        try:
            scope_list = ScopeStore(project, database['id']).list()
        except Exception:
            scope_list = []
        if scope_list:
            out.append((database, scope_list))
    return out


def _plugin_tree(project) -> List[dict]:
    from dmt.plugins.plugin_instance import instance_list
    from dmt.plugins.plugin_item import item_list as plugin_item_list
    out: List[dict] = []
    found = [one for one in instance_list(project, TOOL_ID) if one.plugin and one.plugin.item_list]
    if not found:
        return out
    out.append({'id': TYPE_PLUGIN, 'parentId': None, 'isFolder': True, 'name': 'Plugins', 'nodeKind': 'plugin-list', 'path': '/check-input/plugin', 'text': str(len(found))})
    for instance in found:
        folder = f'{TYPE_PLUGIN}:{instance.plugin_id}'
        thing_list = plugin_item_list(instance)
        kind_one = instance.plugin.item_list[0]
        out.append({'id': folder, 'parentId': TYPE_PLUGIN, 'isFolder': True, 'name': instance.name, 'nodeKind': f'plugin.{instance.plugin_id}', 'path': instance.app_path, 'text': str(len(thing_list)),
                    'make': {'type': TYPE_PLUGIN, 'kind': f'{instance.plugin_id}.{kind_one.what}', 'label': kind_one.label, 'labelNew': kind_one.label_new}, 'plugin': instance.plugin_id, 'instance': instance.id})
        for one in thing_list:
            kind = f'{instance.plugin_id}.{one["what"]}'
            out.append({'id': entry_id(TYPE_PLUGIN, kind, one['id']), 'parentId': folder, 'type': TYPE_PLUGIN, 'kind': kind, 'key': one['id'], 'name': one['name'], 'text': one.get('summary') or '',
                        'nodeKind': f'plugin.{kind}', 'path': one['path'], 'namedList': [], 'missingList': [], 'plugin': instance.plugin_id, 'instance': instance.id, 'what': one['what'],
                        'kindLabel': one['label'], 'needList': [entry_id(TYPE_RESOURCE, need.get('type') or 'database', need['id']) for need in one.get('needList') or []],
                        'timeUpdated': one.get('timeUpdated'), **({'problem': one['problem']} if one.get('problem') else {})})
    return out


# ---------- a base resource as a file of a pack

def resource_file_name(kind: str, key: str, container: str) -> str:
    from dmt.file.file_pack import extension_of
    return f'{RESOURCE_FOLDER}/{kind}/{key}{extension_of(container)}'


def _pack_named(pack: dict, name: str) -> dict:
    """a resource pack under another name: said by the pack, by its main item, and by what the item says of itself"""
    if not name or name == pack.get('name'):
        return pack
    out = dict(pack)
    out['name'] = name
    main = dict(pack['itemList'][0])
    main['name'] = name
    if isinstance(main.get('data'), dict) and 'name' in main['data']:
        main['data'] = {**main['data'], 'name': name}
    out['itemList'] = [main, *pack['itemList'][1:]]
    return out


def resource_file_build(project, kind: str, key: str, name: str = '') -> dict:
    """a base resource of the workspace as its resource file (dmt/file/file_pack.py: the very file its
    Export writes), under the name given: { kind, key, name, file, data (bytes) }"""
    from dmt.core.error import not_found
    from dmt.file.file_kind import FILE_KIND
    from dmt.file.file_pack import pack_build, pack_bytes_build
    resource_kind_check(kind)
    record = project.workspace.record(key)
    if not record or (record.get('kind') or '') != kind:
        raise not_found(f'no {FILE_KIND[kind]["label"].lower()} {key} here')
    pack = _pack_named(pack_build(project, key), str(name or '').strip())
    container = FILE_KIND[kind]['container']
    data, _kept = pack_bytes_build(pack, container)
    return {'kind': kind, 'key': key, 'name': pack.get('name') or key, 'file': resource_file_name(kind, key, container), 'data': data}


def resource_entry_read(file: str, data: bytes) -> dict:
    """a base resource read from an entry of a pack (resource/{kind}/{key}.yaml|zip): { id, type, kind, key,
    name, file, pack }; refused in words when it is no resource file"""
    from dmt.file.file_pack import pack_from_bytes
    pack, _container = pack_from_bytes(data, file)
    kind = str(pack.get('kind') or '')
    key = str(pack.get('key') or '')
    return {'id': entry_id(TYPE_RESOURCE, kind, key), 'type': TYPE_RESOURCE, 'kind': kind, 'key': key, 'name': pack.get('name') or key, 'file': file, 'pack': pack}


def _pack_compared(pack: dict) -> str:
    from dmt.file.file_import import pack_rank_dropped
    from dmt.file.file_pack import pack_hash
    return pack_hash(pack_rank_dropped(pack))


def resource_entry_state(project, entry: dict, tool: str = TOOL_ID, carried: Optional[set] = None) -> dict:
    """what a base resource of a pack is to a workspace: { state: new | same | differs, nameHere?, why? }.
    why: it cannot be taken (a kind this tool does not take; a scope whose database is not here). carried:
    the ids of the entries the pack holds"""
    from dmt.file.file_kind import FILE_KIND, TOOL_LABEL, tool_takes
    from dmt.file.file_pack import pack_build
    kind, key, pack = entry['kind'], entry['key'], entry['pack']
    declared = FILE_KIND.get(kind) or {}
    if not tool_takes(kind, tool) or declared.get('isReadOnly'):
        return {'state': 'new', 'why': f'{TOOL_LABEL.get(tool, tool)} does not take a {(declared.get("label") or kind).lower()}'}
    if declared.get('heldUnder'):
        held = pack.get('heldBy') or {}
        holder = project.workspace.record(str(held.get('key') or ''))
        if not holder or (holder.get('kind') or '') not in declared['holderKindList']:
            in_pack = entry_id(TYPE_RESOURCE, str(held.get('kind') or ''), str(held.get('key') or '')) in (carried or set())
            return {'state': 'new', 'why': (f'{held.get("name") or "what held it"} is in the pack: taken in, it brings its scopes with it' if in_pack
                                             else f'{held.get("name") or "what held it"} is not here: a scope is taken into the database holding it')}
        return {'state': 'new', 'holder': str(held.get('key')), 'holderName': holder.get('name') or str(held.get('key'))}
    record = project.workspace.record(key)
    if not record:
        return {'state': 'new'}
    if (record.get('kind') or '') != kind:
        return {'state': 'differs', 'nameHere': record.get('name') or key}
    try:
        is_same = _pack_compared(pack_build(project, key)) == _pack_compared(pack)
    except Exception:
        is_same = False
    return {'state': 'same' if is_same else 'differs', 'nameHere': record.get('name') or key}


def resource_entry_import(project, entry_list: List[dict], tool: str = TOOL_ID, on_conflict: str = 'copy', name_by: Optional[Dict[str, str]] = None,
                          note_list: Optional[List[str]] = None) -> Tuple[List[dict], Dict[str, str]]:
    """The base resources of a pack taken into a workspace, what is named before what names it (a
    connection, a database, a pool): ([{ entryId, type, kind, id, name, state, path }], { key before: key
    here }). One whose key is free is added under it; one here holding the same is left; one here holding
    something else is taken in beside it under a key of its own (what the other resources of the pack name
    of it follows), or left (skip): **a base resource here is never replaced by a pack**, which is said. A
    scope is copied into the database that held it"""
    from dmt.file.file_import import pack_import
    from dmt.file.file_kind import FILE_KIND, HELD_IMPORT
    from dmt.file.file_pack import value_rekey
    note_list = note_list if note_list is not None else []
    name_by = name_by or {}
    carried = {one['id'] for one in entry_list}
    key_after: Dict[str, str] = {}
    out: List[dict] = []
    ordered = sorted(entry_list, key=lambda one: RESOURCE_ORDER.index(one['kind']) if one['kind'] in RESOURCE_ORDER else len(RESOURCE_ORDER))
    for entry in ordered:
        kind, key = entry['kind'], entry['key']
        declared = FILE_KIND.get(kind) or {}
        label = (declared.get('label') or kind).lower()
        pack = _pack_named(entry['pack'], str(name_by.get(entry['id']) or '').strip())
        said = {'entryId': entry['id'], 'type': TYPE_RESOURCE, 'kind': kind, 'id': key, 'name': pack.get('name') or key}
        state = resource_entry_state(project, entry, tool, carried)
        if state.get('why'):
            note_list.append(f'{said["name"]} ({label}) is not taken: {state["why"]}')
            out.append({**said, 'state': 'skipped'})
            continue
        if declared.get('heldUnder'):
            made = HELD_IMPORT[kind](project, key_after.get(state['holder'], state['holder']), pack, entry.get('file') or '', str(name_by.get(entry['id']) or ''))
            out.append({**said, 'id': made['key'], 'name': made['name'], 'state': 'added', 'path': made['path']})
            continue
        if state['state'] == 'same':
            out.append({**said, 'state': 'same', 'path': f'{declared["pathPrefix"]}{key}'})
            continue
        if state['state'] == 'differs':
            if on_conflict == 'skip':
                out.append({**said, 'state': 'skipped', 'path': f'{declared["pathPrefix"]}{key}'})
                continue
            if on_conflict == 'replace':
                note_list.append(f'{said["name"]} ({label}) is here already, and different: a {label} here is never replaced by a pack, so it is taken in beside it')
        # what it names of the resources taken in under another key before it names them by that key
        for before, after in key_after.items():
            pack = {**pack, 'itemList': [{**one, 'data': value_rekey(one.get('data'), before, after)} for one in pack['itemList']],
                    'needList': value_rekey(pack.get('needList') or [], before, after)}
        made = pack_import(project, copy.deepcopy(pack))
        if made['key'] != key:
            key_after[key] = made['key']
        out.append({**said, 'id': made['key'], 'name': made['name'], 'state': 'copied' if made['key'] != key else 'added', 'path': made['path'], **({'idBefore': key} if made['key'] != key else {})})
    by_id = {one['entryId']: one for one in out}
    return [by_id[one['id']] for one in entry_list if one['id'] in by_id], key_after


# ---------- a thing of a plugin as a file of a pack

def plugin_kind_split(kind: str) -> Tuple[str, str]:
    plugin, _, what = str(kind or '').rpartition('.')
    if not plugin or not what:
        raise invalid(f'a thing of a plugin is of the kind {{plugin}}.{{what}}, not {kind!r}')
    return plugin, what


def plugin_file_name(kind: str, rid: str) -> str:
    plugin, what = plugin_kind_split(kind)
    return f'{PLUGIN_FOLDER}/{plugin}/{what}/{rid}.yaml'


def plugin_file_build(project, kind: str, rid: str, name: str = '') -> dict:
    """a thing of a plugin of the tool as the text of its file, under the name given: { kind, id, name, file, data (bytes) }"""
    from dmt.plugins.plugin_item import instance_of_plugin, item_take
    from dmt.util.fileio import yaml_dump
    plugin, what = plugin_kind_split(kind)
    data = item_take(instance_of_plugin(project, TOOL_ID, plugin), what, rid)
    if str(name or '').strip():
        data['name'] = str(name).strip()
    return {'kind': kind, 'id': rid, 'name': data.get('name') or rid, 'file': plugin_file_name(kind, rid), 'data': yaml_dump(data).encode('utf-8')}


def plugin_entry_read(file: str, plugin: str, what: str, rid: str, value: Any) -> dict:
    if not isinstance(value, dict):
        raise invalid('it holds no mapping of keys')
    kind = f'{plugin}.{what}'
    return {'id': entry_id(TYPE_PLUGIN, kind, rid), 'type': TYPE_PLUGIN, 'kind': kind, 'key': rid, 'name': str(value.get('name') or rid), 'file': file, 'plugin': plugin, 'what': what,
            'data': {**value, 'id': rid}}


def _plugin_instance(project, plugin: str, tool: str):
    """the instance of a plugin a tool holds, or why it holds none"""
    from dmt.plugins.plugin_core import HOST_BY_ID
    from dmt.plugins.plugin_item import instance_of_plugin
    if tool not in HOST_BY_ID:
        return None, 'this tool holds no plugin'
    try:
        instance = instance_of_plugin(project, tool, plugin)
    except Exception as error:
        return None, str(getattr(error, 'message', None) or error)
    if not instance.plugin:
        return None, f'the plugin {plugin} is not of this build'
    return instance, ''


def plugin_entry_state(project, entry: dict, tool: str = TOOL_ID) -> dict:
    from dmt.plugins.plugin_item import item_kind_of, item_state
    instance, why = _plugin_instance(project, entry['plugin'], tool)
    if not instance:
        return {'state': 'new', 'why': why}
    try:
        item_kind_of(instance, entry['what'])
        return item_state(instance, entry['what'], entry['data'])
    except Exception as error:
        return {'state': 'new', 'why': str(getattr(error, 'message', None) or error)}


def plugin_entry_import(project, entry_list: List[dict], tool: str = TOOL_ID, on_conflict: str = 'copy', name_by: Optional[Dict[str, str]] = None,
                        key_after: Optional[Dict[str, str]] = None, note_list: Optional[List[str]] = None) -> List[dict]:
    """the things of plugins of a pack taken into the instances of a tool; what each names of the base
    resources taken in under another key (key_after) names them by that key"""
    from dmt.plugins.plugin_item import item_put
    note_list = note_list if note_list is not None else []
    name_by = name_by or {}
    out = []
    for entry in entry_list:
        said = {'entryId': entry['id'], 'type': TYPE_PLUGIN, 'kind': entry['kind'], 'id': entry['key'], 'name': str(name_by.get(entry['id']) or entry['name'])}
        instance, why = _plugin_instance(project, entry['plugin'], tool)
        if not instance:
            note_list.append(f'{said["name"]} is not taken: {why}')
            out.append({**said, 'state': 'skipped'})
            continue
        data = _ref_rekey(copy.deepcopy(entry['data']), key_after or {})
        try:
            made = item_put(instance, entry['what'], data, str(name_by.get(entry['id']) or ''), on_conflict)
        except Exception as error:
            note_list.append(f'{said["name"]} is not taken: {getattr(error, "message", None) or error}')
            out.append({**said, 'state': 'skipped'})
            continue
        out.append({**said, 'id': made['id'], 'name': made['name'], 'state': made['state'], 'path': made['path'], **({'idBefore': made['idBefore']} if made.get('idBefore') else {})})
    return out


def _ref_rekey(value: Any, key_after: Dict[str, str]) -> Any:
    """a thing of a plugin with its references ({ type, id, name }) to resources taken in under another key following them"""
    if not key_after:
        return value
    if isinstance(value, dict):
        if isinstance(value.get('id'), str) and value.get('type') and value['id'] in key_after and set(value) <= {'type', 'id', 'name'}:
            return {**value, 'id': key_after[value['id']]}
        return {key: _ref_rekey(one, key_after) for key, one in value.items()}
    if isinstance(value, list):
        return [_ref_rekey(one, key_after) for one in value]
    return value


def kind_label(entry_type: str, kind: str) -> str:
    """how a person names the kind of an entry (English: the app has its own words)"""
    if entry_type == TYPE_INPUT:
        return KIND_LABEL.get(kind, kind)
    if entry_type == TYPE_RESOURCE:
        from dmt.file.file_kind import FILE_KIND
        return (FILE_KIND.get(kind) or {}).get('label') or kind
    from dmt.plugins.plugin_core import plugin_find
    plugin, what = plugin_kind_split(kind)
    declared = plugin_find(plugin)
    return next((one.label for one in (declared.item_list if declared else []) if one.what == what), what)
