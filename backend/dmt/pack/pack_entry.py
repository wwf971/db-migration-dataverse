"""The entries of a pack that are no resource of the input tool (doc/dmt_impl_pack.md#the-layout): a resource of
the tools as its resource file, and a thing of a plugin as its file. Every tool hands them on the same way:
Migration check input carries the base resources it finds tables through, the main mode every resource it
writes as a file. Nothing here knows a kind by its name, nor a tool but by its id.

    entry_id(type, kind, id)        the id of an entry as a text: {type}:{kind}:{id}
    resource_kind_list(tool)        the kinds of resource a tool (or several) takes as files, in the order they
                                    are taken in
    resource_file_build(…)          a resource written as the bytes of its resource file, under the name given
    resource_entry_read(…)          one read from a pack: its resource file checked
    resource_entry_state(…)         what it is to a workspace: new | same | differs, and why it cannot be taken
    resource_entry_import(…)        those picked taken into a workspace
    plugin_entry_*                  the same for a thing of a plugin

A tool is named by its id, or several by a list of ids (the main mode: every tool of it): a kind is taken when
one of them takes it.
"""
from __future__ import annotations

import copy
from typing import Any, Dict, Iterable, List, Optional, Tuple, Union

from dmt.core.error import DmtError, invalid

TYPE_INPUT = 'input'
TYPE_RESOURCE = 'resource'
TYPE_PLUGIN = 'plugin'
TYPE_LIST = [TYPE_INPUT, TYPE_RESOURCE, TYPE_PLUGIN]
# a base resource is taken in before what names it: a pool names its connections and its database; a plan
# its databases, and a scope its holder
RESOURCE_ORDER = ['connection', 'database', 'pool', 'mig-plan', 'check-plan', 'scope', 'diagram', 'mig-report', 'check-report']
RESOURCE_SHOWN_ORDER = ['connection', 'pool', 'database', 'scope', 'mig-plan', 'check-plan', 'diagram', 'mig-report', 'check-report']
RESOURCE_FOLDER = 'resource'
PLUGIN_FOLDER = 'plugin'
RESOURCE_LABEL_MANY = {'connection': 'Connections', 'pool': 'Connection pools', 'database': 'Databases', 'scope': 'Scopes of databases',
                       'mig-plan': 'Migration plans', 'check-plan': 'Migration check plans', 'diagram': 'Diagrams',
                       'mig-report': 'Migration execution reports', 'check-report': 'Migration check execution reports'}
# the kinds of base resource a person puts in order (their own api: {kind}/move)
RESOURCE_ORDERED_SET = {'connection', 'database'}
Tool = Union[None, str, Iterable[str]]


def entry_id(entry_type: str, kind: str, rid: str) -> str:
    return f'{entry_type}:{kind}:{rid}'


def tool_list_of(tool: Tool) -> Optional[List[str]]:
    """the tools named: None (any tool), one id, or several"""
    if tool is None:
        return None
    return [tool] if isinstance(tool, str) else [str(one) for one in tool]


def tool_takes_any(kind: str, tool: Tool) -> bool:
    from dmt.file.file_kind import FILE_KIND, tool_takes
    tool_list = tool_list_of(tool)
    if tool_list is None:
        return kind in FILE_KIND
    return any(tool_takes(kind, one) for one in tool_list)


def tool_label_of(tool: Tool) -> str:
    from dmt.file.file_kind import TOOL_LABEL
    tool_list = tool_list_of(tool) or []
    return ' and '.join(TOOL_LABEL.get(one, one) for one in tool_list) or 'This tool'

# ---------- the base resources

def resource_kind_list(tool: Tool = None, is_read_only_taken: bool = False) -> List[str]:
    """the kinds of resource a tool (or any of several; None: any) takes as files, in the order they are taken
    in. is_read_only_taken: with the kinds read only (a report: taken as a copy, never changed)"""
    from dmt.file.file_kind import FILE_KIND
    taken = [kind for kind, one in FILE_KIND.items() if tool_takes_any(kind, tool) and (is_read_only_taken or not one.get('isReadOnly'))]
    return sorted(taken, key=lambda kind: RESOURCE_ORDER.index(kind) if kind in RESOURCE_ORDER else len(RESOURCE_ORDER))


def resource_kind_check(kind: str, tool: Tool = None, is_read_only_taken: bool = False) -> str:
    if kind not in resource_kind_list(tool, is_read_only_taken):
        raise invalid(f'a {kind or "thing"} is no resource this tool hands on as a file: it hands on {", ".join(resource_kind_list(tool, is_read_only_taken))}')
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


def resource_file_build(project, kind: str, key: str, name: str = '', tool: Tool = None, is_read_only_taken: bool = False, include_secret: bool = False,
                        container: Optional[str] = None) -> dict:
    """a base resource of the workspace as its resource file (dmt/file/file_pack.py: the very file its
    Export writes), under the name given: { kind, key, name, file, data (bytes) }. include_secret: the secrets
    of a connection in its file. container: the one it is written in, else its kind's own (yaml: one file,
    every item inline, whatever the kind: a file of its own instead of a pack, dmt/pack/pack_yaml.py; one
    carrying the files of its run is refused, a YAML file holding none)"""
    from dmt.core.error import not_found
    from dmt.file.file_kind import FILE_KIND
    from dmt.file.file_pack import pack_build, pack_bytes_build
    resource_kind_check(kind, tool, is_read_only_taken)
    record = project.workspace.record(key)
    if not record or (record.get('kind') or '') != kind:
        raise not_found(f'no {FILE_KIND[kind]["label"].lower()} {key} here')
    pack = _pack_named(pack_build(project, key, include_secret=include_secret), str(name or '').strip())
    container = container or FILE_KIND[kind]['container']
    if container == 'yaml' and pack.get('fileList'):
        raise invalid(f'{pack.get("name") or key} carries the files of its run ({len(pack["fileList"])}): a YAML file holds none. Export it in a pack, or export the report without the execution')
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


def resource_entry_state(project, entry: dict, tool: Tool = None, carried: Optional[set] = None, is_read_only_taken: bool = False, holder: str = '') -> dict:
    """what a resource of a pack is to a workspace: { state: new | same | differs, nameHere?, why? }.
    why: it cannot be taken (a kind this tool does not take; a scope whose database is not here). carried:
    the ids of the entries the pack holds. is_read_only_taken: a kind read only (a report) is taken, as a
    copy. holder: what a scope is taken into, whatever held it in the pack (the page of a database or a plan
    asked: Import a scope…)"""
    from dmt.file.file_kind import FILE_KIND
    from dmt.file.file_pack import pack_build
    kind, key, pack = entry['kind'], entry['key'], entry['pack']
    declared = FILE_KIND.get(kind) or {}
    if not tool_takes_any(kind, tool) or (declared.get('isReadOnly') and not is_read_only_taken):
        return {'state': 'new', 'why': f'{tool_label_of(tool)} does not take a {(declared.get("label") or kind).lower()}'}
    if declared.get('heldUnder') and holder:
        record = project.workspace.record(holder)
        if not record or (record.get('kind') or '') not in declared['holderKindList'] or '.' in holder:
            return {'state': 'new', 'why': f'{holder} is no {" or ".join(FILE_KIND[one]["label"].lower() for one in declared["holderKindList"])} here'}
        return {'state': 'new', 'holder': holder, 'holderName': record.get('name') or holder}
    if declared.get('heldUnder'):
        held = pack.get('heldBy') or {}
        # what held it is in the pack too: its scopes are in its own file, so the scope comes with it (here already
        # when it is the same as here, in the copy when it is taken in beside), never a second time
        if entry_id(TYPE_RESOURCE, str(held.get('kind') or ''), str(held.get('key') or '')) in (carried or set()):
            return {'state': 'new', 'why': f'{held.get("name") or "what held it"} is in the pack: its scopes come with it'}
        holder = project.workspace.record(str(held.get('key') or ''))
        if not holder or (holder.get('kind') or '') not in declared['holderKindList']:
            return {'state': 'new', 'why': f'{held.get("name") or "what held it"} is not here: a scope is taken into the database or plan holding it'}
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


def resource_entry_import(project, entry_list: List[dict], tool: Tool = None, on_conflict: str = 'copy', name_by: Optional[Dict[str, str]] = None,
                          note_list: Optional[List[str]] = None, is_read_only_taken: bool = False, holder: str = '', file_name: str = '') -> Tuple[List[dict], Dict[str, str]]:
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
    # what each is to the workspace before anything of the pack is taken in, as inspecting it said: a scope whose
    # database the pack carries comes in that database's own file, never a second time as a copy
    state_by = {entry['id']: resource_entry_state(project, entry, tool, carried, is_read_only_taken, holder) for entry in ordered}
    for entry in ordered:
        kind, key = entry['kind'], entry['key']
        declared = FILE_KIND.get(kind) or {}
        label = (declared.get('label') or kind).lower()
        pack = _pack_named(entry['pack'], str(name_by.get(entry['id']) or '').strip())
        said = {'entryId': entry['id'], 'type': TYPE_RESOURCE, 'kind': kind, 'id': key, 'name': pack.get('name') or key}
        state = state_by[entry['id']]
        if state.get('why'):
            note_list.append(f'{said["name"]} ({label}) is not taken: {state["why"]}')
            out.append({**said, 'state': 'skipped'})
            continue
        if declared.get('heldUnder'):
            try:
                # where it came from: the pack, by its file name (the path of an entry names keys of another workspace)
                made = HELD_IMPORT[kind](project, key_after.get(state['holder'], state['holder']), pack, file_name or entry.get('file') or '', str(name_by.get(entry['id']) or ''))
            except DmtError as error:
                note_list.append(f'{said["name"]} ({label}) is not taken: {error.message}')
                out.append({**said, 'state': 'skipped'})
                continue
            out.append({**said, 'id': made['key'], 'name': made['name'], 'state': 'added', 'path': made['path']})
            continue
        if state['state'] == 'same':
            if kind == 'connection':
                # the same connection is here already: the secrets the pack carries and it lacks are filled in
                from dmt.core.resource import ConnectionStore
                from dmt.file.file_import import secret_carried
                here = ConnectionStore(project).secret_read(key)
                missing = {name: value for name, value in secret_carried(pack).items() if name not in here}
                if missing:
                    ConnectionStore(project).secret_set(key, missing)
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
        try:
            made = pack_import(project, copy.deepcopy(pack))
        except DmtError as error:
            # one refused (an example's local connection carried elsewhere) is said, and the others are taken
            note_list.append(f'{said["name"]} ({label}) is not taken: {error.message}')
            out.append({**said, 'state': 'skipped'})
            continue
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


def plugin_file_build(project, kind: str, rid: str, name: str = '', tool: str = 'check-input') -> dict:
    """a thing of a plugin of the tool as the text of its file, under the name given: { kind, id, name, file, data (bytes) }"""
    from dmt.plugins.plugin_item import instance_of_plugin, item_take
    from dmt.util.fileio import yaml_dump
    plugin, what = plugin_kind_split(kind)
    data = item_take(instance_of_plugin(project, tool, plugin), what, rid)
    if str(name or '').strip():
        data['name'] = str(name).strip()
    return {'kind': kind, 'id': rid, 'name': data.get('name') or rid, 'file': plugin_file_name(kind, rid), 'data': yaml_dump(data).encode('utf-8')}


def plugin_entry_read(file: str, plugin: str, what: str, rid: str, value: Any) -> dict:
    if not isinstance(value, dict):
        raise invalid('it holds no mapping of keys')
    kind = f'{plugin}.{what}'
    return {'id': entry_id(TYPE_PLUGIN, kind, rid), 'type': TYPE_PLUGIN, 'kind': kind, 'key': rid, 'name': str(value.get('name') or rid), 'file': file, 'plugin': plugin, 'what': what,
            'data': {**value, 'id': rid}}


def _plugin_instance(project, plugin: str, tool: Tool):
    """the instance of a plugin a tool holds, or why it holds none"""
    from dmt.plugins.plugin_core import HOST_BY_ID
    from dmt.plugins.plugin_item import instance_of_plugin
    # of several tools, the one holding plugins
    tool = next((one for one in tool_list_of(tool) or [] if one in HOST_BY_ID), None)
    if tool is None:
        return None, 'this tool holds no plugin'
    try:
        instance = instance_of_plugin(project, tool, plugin)
    except Exception as error:
        return None, str(getattr(error, 'message', None) or error)
    if not instance.plugin:
        return None, f'the plugin {plugin} is not of this build'
    return instance, ''


def plugin_entry_state(project, entry: dict, tool: Tool = None) -> dict:
    from dmt.plugins.plugin_item import item_kind_of, item_state
    instance, why = _plugin_instance(project, entry['plugin'], tool)
    if not instance:
        return {'state': 'new', 'why': why}
    try:
        item_kind_of(instance, entry['what'])
        return item_state(instance, entry['what'], entry['data'])
    except Exception as error:
        return {'state': 'new', 'why': str(getattr(error, 'message', None) or error)}


def plugin_entry_import(project, entry_list: List[dict], tool: Tool = None, on_conflict: str = 'copy', name_by: Optional[Dict[str, str]] = None,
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
