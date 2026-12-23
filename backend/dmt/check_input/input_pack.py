"""The resources of Migration check input in a pack (doc/chk_impl_input_format.md#a-pack; the container, every
tool's: doc/dmt_impl_pack.md): what a person chose of the input workspace, written as one zip they send;
read again by the input tool (taken into its workspace), by the Migration check (its own resources made of
it: dmt/check/check_input_import.py), and by the tools of the main mode (the resources of theirs it carries).

    {name}.zip
      pack.yaml                 { format: dmt.pack/1, name, description, written: { time, by, version },
                                  entryList: [{ type, kind, id, name, file }], lock? }
      lock.yaml                 a locked pack: the hash of every other file (dmt/pack/pack_container.py)
      versioned-plan/{id}.yaml  each resource of the tool as its file in the input workspace: the same text
      plan/{id}.yaml            (a versioned plan: its history in it, as input_version.find writes it)
      action/{id}.yaml
      scope/{id}.yaml
      choice-map/{id}.yaml
      resource/{kind}/{key}.yaml|.zip    a base resource (a connection, a pool, a database with what was
                                read of it, a scope of a database): its resource file (dmt/file, dmt.resource/1),
                                the very file its own Export writes
      plugin/{plugin}/{what}/{id}.yaml   a thing a plugin of the tool keeps (a query, a comparison): its file

**A pack carries entries of three types** (input_entry.py): the resources of the tool (`input`), the base
resources tables are found through (`resource`) and the things of its plugins (`plugin`). `entryList` says
all of them **in the order the person put them**, each under **the name it was given for the pack** (its
own, unless changed there): a table of contents, the files being the truth. A pack of the format before
(dmt.check-input-pack/1, its resourceList the resources of the tool) is read as one; so is a resource file
of the tools (dmt.resource/1): a pack of one.

- **What a resource chosen names goes with it** (pack_select, a pack made of references alone): the actions
  and scopes of a plan, the option set mappings its actions go through, so a pack is read without anything
  beside it. A pack made of entries (pack_build_entries) holds exactly what the person listed: what is
  named and not in it is said (missingList), and the pack is written all the same.
- **Read**, a pack is checked entry by entry: a file the format refuses is said with why (refusedList)
  and the others are read; an entry climbing out of its folder, or no pack at all, is refused whole.
- **Taken into a workspace** (pack_import), only what is picked, under the names given: a resource whose id
  is free is added; one whose id is here holding the same is left; one here holding something else is, as
  the person chose, replaced (replace), taken in beside it under an id of its own (copy: what the pack's
  resources name of it follows), or left (skip). A base resource here is never replaced: it is taken in
  beside (input_entry.resource_entry_import).
"""
from __future__ import annotations

import copy
import re
from typing import Any, Dict, List, Optional, Tuple

from dmt import __version__
from dmt.pack import pack_container as container
from dmt.check_input.input_format import (KIND_ACTION, KIND_CHOICE_MAP, KIND_LABEL, KIND_LIST, KIND_PLAN, KIND_SCOPE, KIND_VERSIONED_PLAN, id_check, kind_check, name_shown,
                                          reference_list, resource_check, resource_unknown_key_list, version_plan_of)
from dmt.check_input.input_problem import problem_count_of, problem_list_of
from dmt.check_input.input_store import InputStore, _ref_name_set, resource_body, resource_text
from dmt.core.error import invalid
from dmt.util.fileio import yaml_parse
from dmt.util.ids import id_new, time_now

PACK_FORMAT = container.PACK_FORMAT
MANIFEST_NAME = container.MANIFEST_NAME
EXTENSION = container.EXTENSION
ENTRY_REGEX = re.compile(r'^(?P<kind>[a-z][a-z-]*)/(?P<id>[a-z0-9][a-z0-9-]{0,63})\.yaml$')
# a base resource (its resource file) and a thing of a plugin (its file): input_entry.py
RESOURCE_ENTRY_REGEX = re.compile(r'^resource/(?P<kind>[a-z][a-z-]*)/(?P<key>[A-Za-z0-9][A-Za-z0-9_.-]{0,127})\.(?:yaml|zip)$')
PLUGIN_ENTRY_REGEX = re.compile(r'^plugin/(?P<plugin>[a-z0-9][a-z0-9-]{0,63})/(?P<what>[a-z0-9][a-z0-9-]{0,63})/(?P<id>[a-z0-9][a-z0-9-]{0,63})\.yaml$')
ENTRY_SIZE_MAX = 32 * 1024 * 1024
# a database with everything read of it is a file of many tables
RESOURCE_ENTRY_SIZE_MAX = 1024 * 1024 * 1024
ENTRY_COUNT_MAX = 20000
CONFLICT_LIST = ['copy', 'replace', 'skip']
MANIFEST_HEADER = ('A pack of db-migration-tool (doc/dmt_impl_pack.md), written by Migration check input (doc/chk_impl_input_format.md):\n'
                   'each thing a file beside this one. Read by the input tool, or by the Migration check to make its plans of.')


def _name_set(resource: dict, name: str) -> None:
    """a resource given another name (for a pack, or where it is taken in); a versioned plan: its latest
    version says it, the versions before keep theirs"""
    resource['name'] = name
    if resource.get('kind') == KIND_VERSIONED_PLAN and resource.get('versionList'):
        resource['versionList'][-1]['plan']['name'] = name


def ref_check(ref: Any) -> Tuple[str, str]:
    if not isinstance(ref, dict):
        raise invalid('a resource is named { kind, id }')
    return kind_check(ref.get('kind')), id_check(ref.get('id'), 'the id of a resource')


def pack_select(store: InputStore, ref_list: List[dict], is_named_taken: bool = True) -> dict:
    """the resources a pack of these would hold: those chosen, then (is_named_taken) what they name, and
    what that names; what is named and not here. { resourceList, addedList, missingList }"""
    chosen = [ref_check(ref) for ref in ref_list or []]
    seen: Dict[Tuple[str, str], dict] = {}
    added: List[dict] = []
    missing: List[dict] = []
    queue = list(chosen)
    while queue:
        kind, rid = queue.pop(0)
        if (kind, rid) in seen:
            continue
        resource = store.get(kind, rid) if (kind, rid) in chosen else store.find(kind, rid)
        if not resource:
            continue
        seen[(kind, rid)] = resource
        if (kind, rid) not in chosen:
            added.append({'kind': kind, 'id': rid, 'name': name_shown(resource) or rid})
        if resource.get('problem'):
            continue
        for ref_kind, ref_id, ref_name, where in reference_list(resource):
            if not store.find(ref_kind, ref_id):
                missing.append({'kind': ref_kind, 'id': ref_id, 'name': ref_name or ref_id, 'where': where, 'by': {'kind': kind, 'id': rid, 'name': name_shown(resource) or rid}})
            elif is_named_taken:
                queue.append((ref_kind, ref_id))
    ordered = sorted(seen.values(), key=lambda one: (KIND_LIST.index(one['kind']), str(one.get('timeCreated') or ''), one['id']))
    return {'resourceList': ordered, 'addedList': added, 'missingList': missing}


def pack_bytes(resource_list: List[dict], name: str = '', description: str = '', file_list: Optional[List[dict]] = None, entry_list: Optional[List[dict]] = None,
               is_locked: bool = False) -> Tuple[bytes, dict]:
    """resources written as the bytes of a pack, with its manifest. file_list: what it carries beside them,
    each written as it is ([{ file, data (bytes) }]: a base resource, a thing of a plugin); entry_list:
    everything it holds in the order the person put it ([{ type, kind, id, name, file }]), else the resources.
    is_locked: the pack locked (doc/dmt_impl_pack.md#a-locked-pack)"""
    listed = [{'type': 'input', 'kind': one['kind'], 'id': one['id'], 'name': name_shown(one) or one['id'], 'file': f'{one["kind"]}/{one["id"]}.yaml'} for one in resource_list]
    manifest = {'format': PACK_FORMAT, 'name': str(name or ''), 'description': str(description or ''),
                'written': {'time': time_now(), 'by': 'db-migration-tool', 'version': __version__},
                'entryList': entry_list if entry_list is not None else listed}
    data = container.pack_zip_write(manifest, [(f'{one["kind"]}/{one["id"]}.yaml', resource_text(one).encode('utf-8')) for one in resource_list]
                                    + [(one['file'], one['data']) for one in file_list or []], is_locked, MANIFEST_HEADER)
    return data, container.manifest_of(data)['manifest']


def _selected_build(store: InputStore, ref_list: List[dict], is_named_taken: bool) -> Tuple[dict, List[dict]]:
    """(what pack_select says of the resources chosen, the problems of each counted); refused when one of
    them is not read, or none is chosen"""
    selected = pack_select(store, ref_list, is_named_taken)
    unread = [one for one in selected['resourceList'] if one.get('problem')]
    if unread:
        raise invalid(f'{name_shown(unread[0]) or unread[0]["id"]}: {unread[0]["problem"]}. Put it right or leave it out, then write the pack')
    if not selected['resourceList']:
        raise invalid('a pack holds at least one resource: choose what goes into it')
    problem_list = []
    for one in selected['resourceList']:
        count = problem_count_of(problem_list_of(one, store.find))
        if count['error'] or count['warning']:
            problem_list.append({'kind': one['kind'], 'id': one['id'], 'name': name_shown(one) or one['id'], **count})
    return selected, problem_list


def pack_build(store: InputStore, ref_list: List[dict], name: str = '', description: str = '', is_named_taken: bool = True, is_locked: bool = False) -> dict:
    """a pack of the resources chosen: { data (its bytes), manifest, addedList, missingList, problemList }.
    A resource the format refused is not written (it is no resource); one with problems is, and said"""
    selected, problem_list = _selected_build(store, ref_list, is_named_taken)
    data, manifest = pack_bytes(selected['resourceList'], name, description, is_locked=is_locked)
    return {'data': data, 'manifest': manifest, 'addedList': selected['addedList'], 'missingList': selected['missingList'], 'problemList': problem_list}


def _input_built(resource: dict) -> dict:
    """a resource of the tool as a thing built: its file of the fixed format, the very text a pack carries"""
    return {'type': 'input', 'kind': resource['kind'], 'id': resource['id'], 'name': name_shown(resource) or resource['id'], 'data': resource_text(resource).encode('utf-8')}


def yaml_build(store: InputStore, ref_list: List[dict], is_named_taken: bool = True) -> dict:
    """the resources chosen (with what they name), each as a YAML file of its own instead of a pack
    (dmt/pack/pack_yaml.py): { builtList: [{ type, kind, id, name, data }], addedList, missingList, problemList }"""
    selected, problem_list = _selected_build(store, ref_list, is_named_taken)
    return {'builtList': [_input_built(one) for one in selected['resourceList']], 'addedList': selected['addedList'], 'missingList': selected['missingList'], 'problemList': problem_list}


def _entries_build(store: InputStore, entry_list: List[dict], container: Optional[str] = None) -> dict:
    """The entries listed, each built, in their order and once each: { builtList: [{ type, kind, id, name, file,
    data (bytes), fileName? }], resourceList (the resources of the tool among them, as they are written),
    missingList, problemList }. container: the one a base resource is written in, else its kind's own"""
    from dmt.check_input import input_entry as entry
    seen = set()
    chosen: List[Tuple[str, str, str, str, Any]] = []
    for one in entry_list or []:
        entry_type, kind, rid = entry.ref_check(one)
        if (entry_type, kind, rid) in seen:
            continue
        seen.add((entry_type, kind, rid))
        chosen.append((entry_type, kind, rid, str((one.get('name') if isinstance(one, dict) else '') or '').strip(), one.get('fileName') if isinstance(one, dict) else None))
    if not chosen:
        raise invalid('at least one thing is written: choose what' if container else 'a pack holds at least one thing: choose what goes into it')
    resource_by: Dict[Tuple[str, str], dict] = {}
    renamed: List[Tuple[str, str, str]] = []
    for entry_type, kind, rid, said, _file_name in chosen:
        if entry_type != entry.TYPE_INPUT:
            continue
        resource = copy.deepcopy(store.get(kind, rid))
        if resource.get('problem'):
            raise invalid(f'{name_shown(resource) or rid}: {resource["problem"]}. Put it right or leave it out, then write the pack')
        if said and said != name_shown(resource):
            _name_set(resource, said)
            renamed.append((kind, rid, said))
        resource_by[(kind, rid)] = resource
    # a name given for the pack is the name the other resources of the pack name it by
    for kind, rid, said in renamed:
        for other in resource_by.values():
            _ref_name_set(other, kind, rid, said)
    project = store.project
    built_list: List[dict] = []
    for entry_type, kind, rid, said, file_name in chosen:
        if entry_type == entry.TYPE_INPUT:
            resource = resource_by[(kind, rid)]
            one = {**_input_built(resource), 'file': f'{kind}/{rid}.yaml'}
        else:
            built = (entry.resource_file_build(project, kind, rid, said, entry.TOOL_ID, container=container) if entry_type == entry.TYPE_RESOURCE
                     else entry.plugin_file_build(project, kind, rid, said))
            one = {'type': entry_type, 'kind': kind, 'id': rid, 'name': built['name'], 'file': built['file'], 'data': built['data']}
        if file_name is not None:
            one['fileName'] = file_name
        built_list.append(one)
    resource_list = [resource_by[(one['kind'], one['id'])] for one in built_list if one['type'] == entry.TYPE_INPUT]
    missing: List[dict] = []
    problem_list: List[dict] = []
    for one in resource_list:
        for ref_kind, ref_id, ref_name, where in reference_list(one):
            if (ref_kind, ref_id) not in resource_by:
                missing.append({'kind': ref_kind, 'id': ref_id, 'name': ref_name or ref_id, 'where': where, 'isHere': bool(store.find(ref_kind, ref_id)),
                                'by': {'kind': one['kind'], 'id': one['id'], 'name': name_shown(one) or one['id']}})
        count = problem_count_of(problem_list_of(one, store.find))
        if count['error'] or count['warning']:
            problem_list.append({'kind': one['kind'], 'id': one['id'], 'name': name_shown(one) or one['id'], **count})
    return {'builtList': built_list, 'resourceList': resource_list, 'missingList': missing, 'problemList': problem_list}


def pack_build_entries(store: InputStore, entry_list: List[dict], name: str = '', description: str = '', is_locked: bool = False) -> dict:
    """A pack of exactly the entries listed, in their order, each under the name given for the pack:
    { data, manifest, entryList, missingList, problemList }.

        entry_list   [{ type?, kind, id, name? }] (input_entry.ref_check): a resource of the tool, a base
                     resource, a thing of a plugin; name: what it is called in the pack (its own without one).
                     A resource of the tool given another name is named so by the others of the pack too

    What a resource of the tool names and the pack lacks is said (missingList: isHere says whether the
    workspace has it), and the pack written all the same; a resource the format refused is not written"""
    built = _entries_build(store, entry_list)
    listed = [{key: one[key] for key in ('type', 'kind', 'id', 'name', 'file')} for one in built['builtList']]
    file_list = [{'file': one['file'], 'data': one['data']} for one in built['builtList'] if one['type'] != 'input']
    data, manifest = pack_bytes(built['resourceList'], name, description, file_list, listed, is_locked)
    return {'data': data, 'manifest': manifest, 'entryList': listed, 'addedList': [], 'missingList': built['missingList'], 'problemList': built['problemList']}


def yaml_build_entries(store: InputStore, entry_list: List[dict]) -> dict:
    """Exactly the entries listed, each as a YAML file of its own instead of a pack (dmt/pack/pack_yaml.py), under
    the name given ([{ type?, kind, id, name?, fileName? }]): { builtList: [{ type, kind, id, name, fileName?,
    data }], addedList, missingList, problemList }. A resource of the tool is its file of the fixed format, a
    base resource its resource file with every item inline, a thing of a plugin its file: what an entry of a
    pack holds, so each is read again alone (pack_read: a pack of one)"""
    from dmt.pack.pack_yaml import YAML_CONTAINER
    built = _entries_build(store, entry_list, YAML_CONTAINER)
    return {'builtList': built['builtList'], 'addedList': [], 'missingList': built['missingList'], 'problemList': built['problemList']}


def pack_is(data: bytes) -> bool:
    """whether bytes are a pack: a zip holding pack.yaml"""
    return container.is_pack(data)


def pack_read(data: bytes, file_name: str = '') -> dict:
    """A pack read: { fileName, manifest, integrity, resourceList, carriedList, refusedList, noteList,
    entryOrder, isLegacy }. Refused whole: no zip, no manifest, a manifest of another format or of a later
    one, an entry naming a place outside the pack. An entry the format refuses is said in refusedList, the
    others read; what the manifest names and the zip lacks is a note.

    A file holding one thing alone (a resource file of the tools, dmt.resource/1, YAML or zip; a resource
    of the input tool; a thing of a plugin: what Export writes as YAML files, and what a version before packs
    wrote) is read as a pack of one, its entry the file itself. integrity: what dmt/pack/pack_container.py says of the zip
    (a locked pack checked: doc/dmt_impl_pack.md#the-check)"""
    what = file_name or 'the file'
    if not container.is_pack(data):
        return _pack_of_resource_file(data, file_name)
    file_list = container.zip_file_list(data, what)
    file_by = dict(file_list)
    try:
        raw = yaml_parse(file_by[MANIFEST_NAME].decode('utf-8-sig')) or {}
    except Exception as error:
        raise invalid(f'{what}: {MANIFEST_NAME} does not read: {error}')
    checked = container.format_check(raw, what)
    manifest = checked['manifest']
    resource_list, refused_list, note_list = [], [], []
    carried_by: Dict[str, dict] = {}
    seen = set()
    for name, entry_data in file_list:
        if name in (MANIFEST_NAME, container.LOCK_NAME):
            continue
        found = ENTRY_REGEX.match(name)
        if not found or found.group('kind') not in KIND_LIST:
            # a base resource or a thing of a plugin the pack carries: read as its own file says it
            carried = _carried_read(entry_data, name)
            if carried is None:
                note_list.append(f'{name} is nothing a pack holds: left out')
            elif carried.get('why'):
                refused_list.append(carried)
            else:
                carried_by[carried['id']] = carried
            continue
        kind, rid = found.group('kind'), found.group('id')
        try:
            raw_one = yaml_parse(_entry_text(entry_data, name)) or {}
            resource = resource_check({**raw_one, 'kind': raw_one.get('kind') or kind, 'id': raw_one.get('id') or rid} if isinstance(raw_one, dict) else raw_one, kind)
            if resource['id'] != rid:
                raise invalid(f'it says the id {resource["id"]}, and stands as {rid}')
        except Exception as error:
            refused_list.append({'file': name, 'kind': kind, 'id': rid, 'why': str(getattr(error, 'message', None) or error)})
            continue
        unknown = resource_unknown_key_list({**raw_one, 'kind': kind})
        if unknown:
            note_list.append(f'{name}: {", ".join(unknown)} {"is" if len(unknown) == 1 else "are"} not of the format this version reads: left out')
        seen.add((kind, rid))
        resource_list.append(resource)
    # what the manifest says it holds and the zip lacks (entryList; resourceList of the format before)
    file_set = set(file_by)
    for one in [*(manifest.get('entryList') or []), *(manifest.get('resourceList') or [])]:
        if not isinstance(one, dict):
            continue
        said_file = str(one.get('file') or '')
        if said_file and said_file not in file_set and not any(refused.get('file') == said_file for refused in refused_list):
            note = f'the pack says it holds {one.get("name") or one.get("id")} ({one.get("kind")}), and does not'
            if note not in note_list:
                note_list.append(note)
    resource_list.sort(key=lambda one: (KIND_LIST.index(one['kind']), str(one.get('timeCreated') or ''), one['id']))
    return {'fileName': file_name, 'manifest': {key: manifest.get(key) for key in ('format', 'name', 'description', 'written', 'lock', 'copiedFrom', 'base') if manifest.get(key) is not None},
            'integrity': container.pack_integrity(data, what), 'isLegacy': checked['isLegacy'], 'resourceList': resource_list,
            'refusedList': refused_list, 'noteList': note_list, 'carriedList': list(carried_by.values()),
            'entryOrder': _entry_order(manifest, resource_list, list(carried_by.values()))}


RESOURCE_FILE_NOTE = '{what} is a resource file on its own, not in a pack: read as a pack of one'


def _pack_of_resource_file(data: bytes, file_name: str) -> dict:
    """a file holding one thing alone read as a pack of one, its entry the file itself: a resource file of the
    tools (dmt.resource/1; a report a version before wrote as JSON), a resource of the input tool (its file of
    the fixed format) or a thing of a plugin (its file): what Export writes as YAML files, and what a version
    before packs wrote. Refused, in words, when it is none of them"""
    from dmt.check_input import input_entry as entry
    from dmt.file.file_pack import container_of, pack_from_bytes
    what = file_name or 'the file'
    alone = _pack_of_input_file(data, file_name)
    if alone is not None:
        return alone
    try:
        pack, container_said = pack_from_bytes(data, what)
    except Exception as error:
        raise invalid(f'{what} is no pack (a zip holding {MANIFEST_NAME}), nor a resource file on its own: {getattr(error, "message", None) or error}')
    kind, key = str(pack['kind']), str(pack['key'])
    file = entry.resource_file_name(kind, key, container_said if container_said else container_of('', data))
    carried = {'id': entry.entry_id(entry.TYPE_RESOURCE, kind, key), 'type': entry.TYPE_RESOURCE, 'kind': kind, 'key': key, 'name': pack.get('name') or key, 'file': file, 'pack': pack}
    return {'fileName': file_name, 'manifest': {'format': (pack.get('written') or {}).get('format') or 'dmt.resource/1', 'name': pack.get('name') or '', 'description': '',
                                                'written': {key: value for key, value in (pack.get('written') or {}).items() if key in ('time', 'by', 'version')}},
            'integrity': {'isLocked': False, 'packHash': container.sha256_hex(data)}, 'isLegacy': True, 'isResourceFile': True, 'resourceList': [], 'refusedList': [],
            'noteList': [RESOURCE_FILE_NOTE.format(what=what)], 'carriedList': [carried], 'entryOrder': [carried['id']]}


def _pack_of_input_file(data: bytes, file_name: str) -> Optional[dict]:
    """a YAML file holding a resource of the input tool alone (it says the fixed format and its kind) or a thing
    of a plugin alone (it says the format its plugin declares) as a pack of one; None when it is neither.
    What its format refuses is refused in words: there is no other entry to read"""
    from dmt.check_input import input_entry as entry
    from dmt.check_input.input_format import FORMAT_PREFIX
    from dmt.file.file_pack import container_of
    what = file_name or 'the file'
    if container_of('', data) != 'yaml' or len(data) > ENTRY_SIZE_MAX:
        return None
    try:
        raw = yaml_parse(data.decode('utf-8-sig'))
    except Exception:
        return None
    said = str(raw.get('format') or '') if isinstance(raw, dict) else ''
    out = {'fileName': file_name, 'integrity': {'isLocked': False, 'packHash': container.sha256_hex(data)}, 'isLegacy': True, 'isResourceFile': True, 'resourceList': [], 'refusedList': [],
           'noteList': [], 'carriedList': []}
    if said.startswith(FORMAT_PREFIX):
        try:
            resource = resource_check(raw)
        except Exception as error:
            raise invalid(f'{what} is not read: {getattr(error, "message", None) or error}')
        unknown = resource_unknown_key_list({**raw, 'kind': resource['kind']})
        if unknown:
            out['noteList'].append(f'{what}: {", ".join(unknown)} {"is" if len(unknown) == 1 else "are"} not of the format this version reads: left out')
        out.update({'manifest': {'format': said, 'name': name_shown(resource) or '', 'description': '', 'written': {}}, 'resourceList': [resource],
                    'entryOrder': [entry.entry_id(entry.TYPE_INPUT, resource['kind'], resource['id'])]})
    else:
        found = _plugin_kind_of_format(said)
        if not found:
            return None
        plugin, item_what = found
        try:
            carried = entry.plugin_entry_read(entry.plugin_file_name(f'{plugin}.{item_what}', id_check(raw.get('id'), 'the id of a thing')), plugin, item_what, str(raw['id']), raw)
        except Exception as error:
            raise invalid(f'{what} is not read: {getattr(error, "message", None) or error}')
        out.update({'manifest': {'format': said, 'name': carried['name'], 'description': '', 'written': {}}, 'carriedList': [carried], 'entryOrder': [carried['id']]})
    out['noteList'].append(RESOURCE_FILE_NOTE.format(what=what))
    return out


def _plugin_kind_of_format(said: str) -> Optional[Tuple[str, str]]:
    """(plugin, what) of the kind of thing whose file says this format (PluginItemKind.file_format: its
    number may differ, the plugin reads it or refuses it); None when no plugin declares it"""
    from dmt.plugins import plugin_load
    from dmt.plugins.plugin_core import PLUGIN_BY_ID
    stem = said.split('/')[0]
    if not stem:
        return None
    plugin_load()
    for plugin in PLUGIN_BY_ID.values():
        for kind in plugin.item_list:
            if kind.file_format and kind.file_format.split('/')[0] == stem:
                return plugin.id, kind.what
    return None


def _carried_read(data: bytes, name: str) -> Optional[dict]:
    """a base resource (resource/{kind}/{key}.yaml|zip) or a thing of a plugin (plugin/{plugin}/{what}/{id}.yaml)
    a pack carries, read: its entry (dmt/pack/pack_entry.py); { file, kind, id, why } when its file is not read;
    None when the entry is neither"""
    from dmt.check_input import input_entry as entry
    found = RESOURCE_ENTRY_REGEX.match(name)
    if found:
        try:
            if len(data) > RESOURCE_ENTRY_SIZE_MAX:
                raise invalid('it is larger than a file of a resource may be')
            return entry.resource_entry_read(name, data)
        except Exception as error:
            return {'file': name, 'kind': found.group('kind'), 'id': found.group('key'), 'why': str(getattr(error, 'message', None) or error)}
    found = PLUGIN_ENTRY_REGEX.match(name)
    if found:
        try:
            return entry.plugin_entry_read(name, found.group('plugin'), found.group('what'), found.group('id'), yaml_parse(_entry_text(data, name)))
        except Exception as error:
            return {'file': name, 'kind': f'{found.group("plugin")}.{found.group("what")}', 'id': found.group('id'), 'why': str(getattr(error, 'message', None) or error)}
    return None


def _entry_order(manifest: dict, resource_list: List[dict], carried_list: List[dict]) -> List[str]:
    """the ids of everything a pack holds, in the order its manifest lists them (entryList: the order the
    person put them); what the manifest does not list comes after, the resources of the tool first"""
    from dmt.check_input import input_entry as entry
    held = [entry.entry_id(entry.TYPE_INPUT, one['kind'], one['id']) for one in resource_list] + [one['id'] for one in carried_list]
    held_set = set(held)
    out: List[str] = []
    for one in manifest.get('entryList') or []:
        if not isinstance(one, dict):
            continue
        # matched against what the pack holds alone: a kind the input tool does not take (a plan of the main
        # mode, a diagram, a report) keeps its place in the order too
        said = entry.entry_id(str(one.get('type') or entry.TYPE_INPUT), str(one.get('kind') or ''), str(one.get('id') or ''))
        if said in held_set and said not in out:
            out.append(said)
    return out + [one for one in held if one not in out]


def _entry_text(data: bytes, name: str) -> str:
    if len(data) > ENTRY_SIZE_MAX:
        raise invalid(f'{name} of the pack is larger than a resource may be')
    try:
        return data.decode('utf-8')
    except UnicodeDecodeError:
        raise invalid(f'{name} of the pack is no UTF-8 text')


def pack_find(pack: dict):
    """resource_find over the resources of a pack (input_problem.py)"""
    by = {(one['kind'], one['id']): one for one in pack['resourceList']}
    return lambda kind, rid: by.get((kind, rid))


def pack_describe(pack: dict, store: Optional[InputStore] = None, project=None, tool: Any = 'check-input', is_read_only_taken: bool = False, holder: str = '') -> dict:
    """what a pack holds, for a person to look at before anything is written: each resource with what it
    is, its problems, and (store given) what it is to the workspace: new, the same as here, or differing.

    entryList says everything the pack holds in its order, the base resources and the things of plugins
    it carries too: [{ id, type, kind, key, name, summary, state?, nameHere?, why?, error, warning,
    namedList }]. state and why (it cannot be taken, in words) are said against a workspace: the input
    one (store), or the one of another tool reading the pack (project, tool: an id, or the ids of a mode).
    integrity: whether it is locked, and a locked one whether its files hold (doc/dmt_impl_pack.md#the-check)"""
    from dmt.check_input import input_entry as entry
    find = pack_find(pack)
    project = project if project is not None else (store.project if store is not None else None)
    out = []
    by_id: Dict[str, dict] = {}
    carried_id_set = {one['id'] for one in pack.get('carriedList') or []}
    for one in pack['resourceList']:
        count = problem_count_of(problem_list_of(one, find))
        said = {'kind': one['kind'], 'id': one['id'], 'name': name_shown(one) or one['id'], 'summary': summary_text(one), **count}
        if store is not None:
            here = store.find(one['kind'], one['id'])
            said['state'] = state_against(here, one)
            if here:
                said['nameHere'] = name_shown(here) or here['id']
                if one['kind'] == KIND_VERSIONED_PLAN and not here.get('problem'):
                    said['versionCountHere'] = len(here['versionList'])
        out.append(said)
        named = [entry.entry_id(entry.TYPE_INPUT, ref_kind, ref_id) for ref_kind, ref_id, _name, _where in reference_list(one) if find(ref_kind, ref_id)]
        by_id[entry.entry_id(entry.TYPE_INPUT, one['kind'], one['id'])] = {**said, 'id': entry.entry_id(entry.TYPE_INPUT, one['kind'], one['id']), 'type': entry.TYPE_INPUT, 'key': one['id'],
                                                                             'isUnnamed': not name_shown(one), 'namedList': list(dict.fromkeys(named)), 'canReplace': True}
    for one in pack.get('carriedList') or []:
        said = {'id': one['id'], 'type': one['type'], 'kind': one['kind'], 'key': one['key'], 'name': one['name'], 'file': one['file'], 'error': 0, 'warning': 0, 'namedList': [],
                'kindLabel': entry.kind_label(one['type'], one['kind']), 'summary': ''}
        if one['type'] == entry.TYPE_RESOURCE:
            held = one['pack'].get('heldBy') or {}
            if held:
                said['heldBy'] = {'kind': held.get('kind') or '', 'key': held.get('key') or '', 'name': held.get('name') or ''}
            said['itemCount'] = len(one['pack'].get('itemList') or [])
            if one['kind'] == 'scope':
                # what a scope holds, in numbers: what is asked before it is taken into a database or a plan
                main = (one['pack'].get('itemList') or [{}])[0].get('data') or {}
                if isinstance(main, dict):
                    said['scope'] = {'type': main.get('type'), 'itemCount': len(main.get('itemList') or []), 'groupCount': len(main.get('groupList') or [])}
            if project is not None:
                said.update(entry.resource_entry_state(project, one, tool, carried_id_set, is_read_only_taken, holder))
        else:
            said.update({'plugin': one['plugin'], 'what': one['what']})
            if project is not None:
                said.update(entry.plugin_entry_state(project, one, tool))
                said['canReplace'] = True
        by_id[one['id']] = said
    missing = []
    for one in pack['resourceList']:
        for ref_kind, ref_id, ref_name, where in reference_list(one):
            if not find(ref_kind, ref_id):
                is_here = bool(store and store.find(ref_kind, ref_id))
                missing.append({'kind': ref_kind, 'id': ref_id, 'name': ref_name or ref_id, 'where': where, 'isHere': is_here, 'by': {'kind': one['kind'], 'id': one['id'], 'name': name_shown(one) or one['id']}})
    order = pack.get('entryOrder') or list(by_id)
    return {'fileName': pack.get('fileName') or '', 'manifest': pack['manifest'], 'integrity': pack.get('integrity') or {'isLocked': False},
            'isLegacy': bool(pack.get('isLegacy')), 'isResourceFile': bool(pack.get('isResourceFile')), 'resourceList': out, 'refusedList': pack['refusedList'], 'noteList': pack['noteList'], 'missingList': missing,
            'countByKind': {kind: sum(1 for one in out if one['kind'] == kind) for kind in KIND_LIST},
            'entryList': [by_id[one] for one in order if one in by_id]}


def state_against(here: Optional[dict], one: dict) -> str:
    """what a resource of a pack is to the one of its id here: new, same, differs; of a versioned plan also
    continues (the pack holds its history here and more versions: they are added) and earlier (here holds
    the pack's history and more: nothing to take)"""
    if not here:
        return 'new'
    if here.get('problem'):
        return 'differs'
    if one['kind'] == KIND_VERSIONED_PLAN:
        from dmt.check_input.input_version import history_relation
        relation = history_relation(here, one)
        if relation in ('continues', 'earlier'):
            return relation
        if relation == 'same':
            return 'same' if resource_body(here) == resource_body(one) else 'differs'
        return 'differs'
    return 'same' if resource_body(here) == resource_body(one) else 'differs'


def summary_text(resource: dict) -> str:
    """what a resource holds, in a few words (English: the app words lists itself from the counts)"""
    kind = resource.get('kind')
    if resource.get('problem'):
        return resource['problem']
    if kind == KIND_PLAN:
        count = len(resource.get('actionList') or [])
        return f'{count} action{"" if count == 1 else "s"}'
    if kind == KIND_VERSIONED_PLAN:
        count = len(version_plan_of(resource).get('actionList') or [])
        version = len(resource.get('versionList') or [])
        return f'{count} action{"" if count == 1 else "s"} · {version} version{"" if version == 1 else "s"}'
    if kind == KIND_ACTION:
        if resource.get('check') != 'row-compare':
            return 'row count'
        compared = sum(1 for rule in resource.get('columnList') or [] if rule.get('compare') != 'ignore')
        return f'row comparison · {compared} column{"" if compared == 1 else "s"} compared'
    if kind == KIND_SCOPE:
        count = len(resource.get('itemList') or [])
        return f'{count} {"table" if resource.get("type") == "table" else "option set"}{"" if count == 1 else "s"}'
    if kind == KIND_CHOICE_MAP:
        count = len(resource.get('optionList') or [])
        return f'{count} pair{"" if count == 1 else "s"}'
    return ''


def pack_import(store: InputStore, pack: dict, on_conflict: str = 'copy', pick_list: Optional[List[Any]] = None, name_by: Optional[Dict[str, str]] = None) -> dict:
    """What is picked of a pack taken into the workspace: { importedList: [{ entryId, type, kind, id, name,
    state, idBefore?, path? }], noteList, count }, state added | replaced | copied | same | skipped.

        pick_list   only these of the pack: entries ({ type?, kind, id } or their ids as texts; one saying
                    no type is a resource of the tool). None: everything it holds
        name_by     { entry id: the name it gets here }: its own without one. A resource of the tool given
                    another name is named so by the others taken in with it

    The resources of the tool first (what names one taken in under another id follows it), then the base
    resources, what is named before what names it, then the things of the plugins: a base resource taken in
    under another key is named by that key by what is taken in after it"""
    from dmt.check_input import input_entry as entry
    if on_conflict not in CONFLICT_LIST:
        raise invalid(f'a resource already here is taken as one of {", ".join(CONFLICT_LIST)}')
    name_by = {str(key): str(value).strip() for key, value in (name_by or {}).items() if str(value or '').strip()}
    picked = None
    if pick_list is not None:
        picked = []
        for ref in pick_list:
            said = entry.entry_id(*entry.ref_check(ref))
            if said not in picked:
                picked.append(said)
    input_id = lambda one: entry.entry_id(entry.TYPE_INPUT, one['kind'], one['id'])  # noqa: E731
    taken = [copy.deepcopy(one) for one in pack['resourceList'] if picked is None or input_id(one) in picked]
    carried = [one for one in pack.get('carriedList') or [] if picked is None or one['id'] in picked]
    if not taken and not carried:
        raise invalid('nothing of the pack was chosen')
    # a name given here is the name the others taken in name it by
    for one in taken:
        said = name_by.get(input_id(one))
        if said and said != name_shown(one):
            _name_set(one, said)
            for other in taken:
                _ref_name_set(other, one['kind'], one['id'], said)
    # first what each becomes, so that what names a resource taken in under another id follows it
    plan: List[Tuple[dict, str, str]] = []
    id_after: Dict[Tuple[str, str], str] = {}
    for one in taken:
        here = store.find(one['kind'], one['id'])
        relation = state_against(here, one)
        if not here:
            state = 'added'
        elif relation in ('same', 'earlier'):
            state = 'same'
        elif relation == 'continues':
            # a versioned plan whose history here the pack goes on from: its later versions added, whatever
            # is chosen for what differs (nothing here is lost)
            state = 'extended'
        elif on_conflict == 'replace':
            state = 'replaced'
        elif on_conflict == 'skip':
            state = 'skipped'
        else:
            state = 'copied'
            id_after[(one['kind'], one['id'])] = id_new()
        plan.append((one, state, id_after.get((one['kind'], one['id']), one['id'])))
    done: Dict[str, dict] = {}
    for one, state, rid in plan:
        before = one['id']
        said = {'entryId': input_id(one), 'type': entry.TYPE_INPUT, 'kind': one['kind']}
        if state in ('same', 'skipped'):
            done[said['entryId']] = {**said, 'id': before, 'name': name_shown(one) or before, 'state': state, 'path': f'/check-input/{one["kind"]}/{before}'}
            continue
        _reference_follow(one, id_after)
        one['id'] = rid
        if state == 'copied':
            one['timeCreated'] = time_now()
        written = store.write({**one, 'timeUpdated': one.get('timeUpdated') or time_now()})
        done[said['entryId']] = {**said, 'id': written['id'], 'name': name_shown(written) or written['id'], 'state': state, 'path': f'/check-input/{written["kind"]}/{written["id"]}',
                                 **({'idBefore': before} if rid != before else {})}
    note_list = list(pack['noteList'])
    if carried:
        project = store.project
        resource_out, key_after = entry.resource_entry_import(project, [one for one in carried if one['type'] == entry.TYPE_RESOURCE], entry.TOOL_ID, on_conflict, name_by, note_list,
                                                              file_name=pack.get('fileName') or '')
        plugin_out = entry.plugin_entry_import(project, [one for one in carried if one['type'] == entry.TYPE_PLUGIN], entry.TOOL_ID, on_conflict, name_by, key_after, note_list)
        for one in resource_out + plugin_out:
            done[one['entryId']] = one
    order = picked if picked is not None else (pack.get('entryOrder') or list(done))
    out = [done[one] for one in order if one in done] + [one for key, one in done.items() if key not in order]
    return {'importedList': out, 'refusedList': pack['refusedList'], 'noteList': note_list,
            'count': {state: sum(1 for one in out if one['state'] == state) for state in ('added', 'replaced', 'copied', 'same', 'skipped', 'extended')}}


def _reference_follow(resource: dict, id_after: Dict[Tuple[str, str], str]) -> None:
    """what a resource names of the resources taken in under another id, named by that id from now on (a
    versioned plan: in every version)"""
    if not id_after:
        return
    if resource['kind'] == KIND_VERSIONED_PLAN:
        for version in resource.get('versionList') or []:
            plan = version['plan']
            for said in (plan.get('scope') or {}).values():
                for ref in said.values():
                    ref['id'] = id_after.get((KIND_SCOPE, ref['id']), ref['id'])
            for action in plan.get('actionList') or []:
                _rule_map_follow(action, id_after)
        return
    if resource['kind'] == KIND_PLAN:
        for one in resource.get('actionList') or []:
            one['id'] = id_after.get((KIND_ACTION, one['id']), one['id'])
        for said in (resource.get('scope') or {}).values():
            for ref in said.values():
                ref['id'] = id_after.get((KIND_SCOPE, ref['id']), ref['id'])
    if resource['kind'] == KIND_ACTION:
        _rule_map_follow(resource, id_after)


def _rule_map_follow(action: dict, id_after: Dict[Tuple[str, str], str]) -> None:
    for rule in action.get('columnList') or []:
        ref = (rule.get('choice') or {}).get('map') or {}
        if ref.get('ref'):
            ref['ref'] = id_after.get((KIND_CHOICE_MAP, ref['ref']), ref['ref'])


def pack_file_name(name: str, resource_list: List[dict]) -> str:
    """the name a pack is written under when none is given: its own, else its only thing's, else what it is"""
    only = resource_list[0] if len(resource_list) == 1 else None
    said = name or ((only.get('name') if only.get('type') else name_shown(only)) if only else '')
    text = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', '-', str(said or '')).strip(' .-')
    return f'{text[:100] or "migration-check-input"}{EXTENSION}'


def kind_label(kind: str) -> str:
    return KIND_LABEL.get(kind, kind)
