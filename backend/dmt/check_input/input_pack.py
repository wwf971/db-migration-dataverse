"""A pack of Migration check input (doc/chk_impl_input_format.md#a-pack): resources chosen, written as one
zip a person sends; read again by the input tool (taken into its workspace) or by the Migration check
(its own resources made of it: dmt/check/check_input_import.py).

    {name}.zip
      pack.yaml                 { format: dmt.check-input-pack/1, name, description, written: { time, by,
                                  version }, resourceList: [{ kind, id, name, file }] }
      plan/{id}.yaml            each resource as its file in the input workspace: the same text
      action/{id}.yaml
      scope/{id}.yaml
      choice-map/{id}.yaml

- **What a resource chosen names goes with it** (pack_select): the actions and scopes of a plan, the
  option set mappings its actions go through, so a pack is read without anything beside it. What it names
  and is not here is said (missingList), and the pack is written all the same.
- **Read**, a pack is checked entry by entry: a file the format refuses is said with why (refusedList)
  and the others are read; an entry climbing out of its folder, or no pack at all, is refused whole.
- **Taken into a workspace** (pack_import), a resource whose id is free is added; one whose id is here
  holding the same is left; one here holding something else is, as the person chose, replaced (replace),
  taken in beside it under an id of its own (copy: what the pack's resources name of it follows), or left
  (skip).
"""
from __future__ import annotations

import copy
import io
import re
import zipfile
from typing import Any, Dict, List, Optional, Tuple

from dmt import __version__
from dmt.check_input.input_format import (KIND_ACTION, KIND_CHOICE_MAP, KIND_LABEL, KIND_LIST, KIND_PLAN, KIND_SCOPE, id_check, kind_check, name_shown, reference_list,
                                          resource_check, resource_unknown_key_list)
from dmt.check_input.input_problem import problem_count_of, problem_list_of
from dmt.check_input.input_store import InputStore, resource_body, resource_text
from dmt.core.error import invalid
from dmt.util.fileio import yaml_dump, yaml_parse
from dmt.util.ids import id_new, time_now

PACK_FORMAT_PREFIX = 'dmt.check-input-pack/'
PACK_FORMAT_NUMBER = 1
PACK_FORMAT = f'{PACK_FORMAT_PREFIX}{PACK_FORMAT_NUMBER}'
MANIFEST_NAME = 'pack.yaml'
EXTENSION = '.zip'
ENTRY_REGEX = re.compile(r'^(?P<kind>[a-z][a-z-]*)/(?P<id>[a-z0-9][a-z0-9-]{0,63})\.yaml$')
ENTRY_SIZE_MAX = 32 * 1024 * 1024
ENTRY_COUNT_MAX = 20000
CONFLICT_LIST = ['copy', 'replace', 'skip']
MANIFEST_HEADER = ('A pack of Migration check input (doc/chk_impl_input_format.md): resources written with the input tool,\n'
                   'each a YAML file beside this one. Read by the input tool, or by the Migration check to make its plans of.')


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


def pack_bytes(resource_list: List[dict], name: str = '', description: str = '') -> Tuple[bytes, dict]:
    """resources written as the bytes of a pack, with its manifest"""
    manifest = {'format': PACK_FORMAT, 'name': str(name or ''), 'description': str(description or ''),
                'written': {'time': time_now(), 'by': 'db-migration-tool', 'version': __version__},
                'resourceList': [{'kind': one['kind'], 'id': one['id'], 'name': name_shown(one) or one['id'], 'file': f'{one["kind"]}/{one["id"]}.yaml'} for one in resource_list]}
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, 'w', zipfile.ZIP_DEFLATED) as archive:
        head = ''.join(f'# {line}\n' for line in MANIFEST_HEADER.splitlines())
        archive.writestr(MANIFEST_NAME, head + yaml_dump(manifest))
        for one in resource_list:
            archive.writestr(f'{one["kind"]}/{one["id"]}.yaml', resource_text(one))
    return stream.getvalue(), manifest


def pack_build(store: InputStore, ref_list: List[dict], name: str = '', description: str = '', is_named_taken: bool = True) -> dict:
    """a pack of the resources chosen: { data (its bytes), manifest, addedList, missingList, problemList }.
    A resource the format refused is not written (it is no resource); one with problems is, and said"""
    selected = pack_select(store, ref_list, is_named_taken)
    unread = [one for one in selected['resourceList'] if one.get('problem')]
    if unread:
        raise invalid(f'{name_shown(unread[0]) or unread[0]["id"]}: {unread[0]["problem"]}. Put it right or leave it out, then write the pack')
    if not selected['resourceList']:
        raise invalid('a pack holds at least one resource: choose what goes into it')
    data, manifest = pack_bytes(selected['resourceList'], name, description)
    problem_list = []
    for one in selected['resourceList']:
        count = problem_count_of(problem_list_of(one, store.find))
        if count['error'] or count['warning']:
            problem_list.append({'kind': one['kind'], 'id': one['id'], 'name': name_shown(one) or one['id'], **count})
    return {'data': data, 'manifest': manifest, 'addedList': selected['addedList'], 'missingList': selected['missingList'], 'problemList': problem_list}


def pack_is(data: bytes) -> bool:
    """whether bytes are a pack of the input tool: a zip holding its manifest"""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            return MANIFEST_NAME in archive.namelist()
    except Exception:
        return False


def pack_read(data: bytes, file_name: str = '') -> dict:
    """A pack read: { fileName, manifest, resourceList, refusedList: [{ file, why }], noteList }. Refused
    whole: no zip, no manifest, a manifest of another format or of a later one, an entry naming a place
    outside the pack. An entry the format refuses is said in refusedList, the others read; a resource the
    manifest names and the zip lacks, or the reverse, is a note"""
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except Exception:
        raise invalid(f'{file_name or "the file"} is no pack of Migration check input: a pack is a zip written by its Export')
    with archive:
        info_list = archive.infolist()
        if len(info_list) > ENTRY_COUNT_MAX:
            raise invalid(f'the pack holds more than {ENTRY_COUNT_MAX} entries')
        name_set = {info.filename for info in info_list}
        if MANIFEST_NAME not in name_set:
            raise invalid(f'{file_name or "the file"} is no pack of Migration check input: it holds no {MANIFEST_NAME}')
        manifest = yaml_parse(_entry_text(archive, MANIFEST_NAME)) or {}
        if not isinstance(manifest, dict) or not str(manifest.get('format') or '').startswith(PACK_FORMAT_PREFIX):
            raise invalid(f'{MANIFEST_NAME} says the format {manifest.get("format") if isinstance(manifest, dict) else None}, not {PACK_FORMAT}')
        try:
            number = int(str(manifest['format'])[len(PACK_FORMAT_PREFIX):])
        except ValueError:
            raise invalid(f'{MANIFEST_NAME} says the format {manifest["format"]}, not {PACK_FORMAT}')
        if number > PACK_FORMAT_NUMBER:
            raise invalid(f'the pack is written in the format {manifest["format"]}, which this version of the tool does not read yet (it reads up to {PACK_FORMAT}): update the tool')
        resource_list, refused_list, note_list = [], [], []
        seen = set()
        for info in info_list:
            name = info.filename
            if name == MANIFEST_NAME or name.endswith('/'):
                continue
            if name.startswith('/') or '..' in name.split('/') or '\\' in name or ':' in name:
                raise invalid(f'the pack names a file outside itself ({name}): it is not read')
            found = ENTRY_REGEX.match(name)
            if not found or found.group('kind') not in KIND_LIST:
                note_list.append(f'{name} is no resource of the input tool: left out')
                continue
            kind, rid = found.group('kind'), found.group('id')
            try:
                raw = yaml_parse(_entry_text(archive, name)) or {}
                resource = resource_check({**raw, 'kind': raw.get('kind') or kind, 'id': raw.get('id') or rid} if isinstance(raw, dict) else raw, kind)
                if resource['id'] != rid:
                    raise invalid(f'it says the id {resource["id"]}, and stands as {rid}')
            except Exception as error:
                refused_list.append({'file': name, 'kind': kind, 'id': rid, 'why': str(getattr(error, 'message', None) or error)})
                continue
            unknown = resource_unknown_key_list({**raw, 'kind': kind})
            if unknown:
                note_list.append(f'{name}: {", ".join(unknown)} {"is" if len(unknown) == 1 else "are"} not of the format this version reads: left out')
            seen.add((kind, rid))
            resource_list.append(resource)
    for one in manifest.get('resourceList') or []:
        if isinstance(one, dict) and (one.get('kind'), one.get('id')) not in seen and not any(refused['kind'] == one.get('kind') and refused['id'] == one.get('id') for refused in refused_list):
            note_list.append(f'the pack says it holds {one.get("name") or one.get("id")} ({one.get("kind")}), and does not')
    resource_list.sort(key=lambda one: (KIND_LIST.index(one['kind']), str(one.get('timeCreated') or ''), one['id']))
    return {'fileName': file_name, 'manifest': {key: manifest.get(key) for key in ('format', 'name', 'description', 'written')}, 'resourceList': resource_list,
            'refusedList': refused_list, 'noteList': note_list}


def _entry_text(archive: zipfile.ZipFile, name: str) -> str:
    info = archive.getinfo(name)
    if info.file_size > ENTRY_SIZE_MAX:
        raise invalid(f'{name} of the pack is larger than a resource may be')
    try:
        return archive.read(name).decode('utf-8')
    except UnicodeDecodeError:
        raise invalid(f'{name} of the pack is no UTF-8 text')


def pack_find(pack: dict):
    """resource_find over the resources of a pack (input_problem.py)"""
    by = {(one['kind'], one['id']): one for one in pack['resourceList']}
    return lambda kind, rid: by.get((kind, rid))


def pack_describe(pack: dict, store: Optional[InputStore] = None) -> dict:
    """what a pack holds, for a person to look at before anything is written: each resource with what it
    is, its problems, and (store given) what it is to the workspace: new, the same as here, or differing"""
    find = pack_find(pack)
    out = []
    for one in pack['resourceList']:
        count = problem_count_of(problem_list_of(one, find))
        entry = {'kind': one['kind'], 'id': one['id'], 'name': name_shown(one) or one['id'], 'summary': summary_text(one), **count}
        if store is not None:
            here = store.find(one['kind'], one['id'])
            entry['state'] = 'new' if not here else 'same' if not here.get('problem') and resource_body(here) == resource_body(one) else 'differs'
            if here:
                entry['nameHere'] = name_shown(here) or here['id']
        out.append(entry)
    missing = []
    for one in pack['resourceList']:
        for ref_kind, ref_id, ref_name, where in reference_list(one):
            if not find(ref_kind, ref_id):
                is_here = bool(store and store.find(ref_kind, ref_id))
                missing.append({'kind': ref_kind, 'id': ref_id, 'name': ref_name or ref_id, 'where': where, 'isHere': is_here, 'by': {'kind': one['kind'], 'id': one['id'], 'name': name_shown(one) or one['id']}})
    return {'fileName': pack.get('fileName') or '', 'manifest': pack['manifest'], 'resourceList': out, 'refusedList': pack['refusedList'], 'noteList': pack['noteList'], 'missingList': missing,
            'countByKind': {kind: sum(1 for one in out if one['kind'] == kind) for kind in KIND_LIST}}


def summary_text(resource: dict) -> str:
    """what a resource holds, in a few words (English: the app words lists itself from the counts)"""
    kind = resource.get('kind')
    if resource.get('problem'):
        return resource['problem']
    if kind == KIND_PLAN:
        count = len(resource.get('actionList') or [])
        return f'{count} action{"" if count == 1 else "s"}'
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


def pack_import(store: InputStore, pack: dict, on_conflict: str = 'copy', pick_list: Optional[List[dict]] = None) -> dict:
    """The resources of a pack taken into the workspace: { importedList: [{ kind, id, name, state, idBefore? }] },
    state added | replaced | copied | same | skipped. pick_list: only these of the pack ([{ kind, id }])"""
    if on_conflict not in CONFLICT_LIST:
        raise invalid(f'a resource already here is taken as one of {", ".join(CONFLICT_LIST)}')
    picked = {ref_check(ref) for ref in pick_list} if pick_list is not None else None
    taken = [copy.deepcopy(one) for one in pack['resourceList'] if picked is None or (one['kind'], one['id']) in picked]
    if not taken:
        raise invalid('nothing of the pack was chosen')
    # first what each becomes, so that what names a resource taken in under another id follows it
    plan: List[Tuple[dict, str, str]] = []
    id_after: Dict[Tuple[str, str], str] = {}
    for one in taken:
        here = store.find(one['kind'], one['id'])
        if not here:
            state = 'added'
        elif not here.get('problem') and resource_body(here) == resource_body(one):
            state = 'same'
        elif on_conflict == 'replace':
            state = 'replaced'
        elif on_conflict == 'skip':
            state = 'skipped'
        else:
            state = 'copied'
            id_after[(one['kind'], one['id'])] = id_new()
        plan.append((one, state, id_after.get((one['kind'], one['id']), one['id'])))
    out = []
    for one, state, rid in plan:
        before = one['id']
        if state in ('same', 'skipped'):
            out.append({'kind': one['kind'], 'id': before, 'name': name_shown(one) or before, 'state': state})
            continue
        _reference_follow(one, id_after)
        one['id'] = rid
        if state == 'copied':
            one['timeCreated'] = time_now()
        written = store.write({**one, 'timeUpdated': one.get('timeUpdated') or time_now()})
        out.append({'kind': written['kind'], 'id': written['id'], 'name': name_shown(written) or written['id'], 'state': state, **({'idBefore': before} if rid != before else {})})
    return {'importedList': out, 'refusedList': pack['refusedList'], 'noteList': pack['noteList'],
            'count': {state: sum(1 for one in out if one['state'] == state) for state in ('added', 'replaced', 'copied', 'same', 'skipped')}}


def _reference_follow(resource: dict, id_after: Dict[Tuple[str, str], str]) -> None:
    """what a resource names of the resources taken in under another id, named by that id from now on"""
    if not id_after:
        return
    if resource['kind'] == KIND_PLAN:
        for one in resource.get('actionList') or []:
            one['id'] = id_after.get((KIND_ACTION, one['id']), one['id'])
        for said in (resource.get('scope') or {}).values():
            for ref in said.values():
                ref['id'] = id_after.get((KIND_SCOPE, ref['id']), ref['id'])
    if resource['kind'] == KIND_ACTION:
        for rule in resource.get('columnList') or []:
            ref = (rule.get('choice') or {}).get('map') or {}
            if ref.get('ref'):
                ref['ref'] = id_after.get((KIND_CHOICE_MAP, ref['ref']), ref['ref'])


def pack_file_name(name: str, resource_list: List[dict]) -> str:
    """the name a pack is written under when none is given: its own, else its only resource's, else what it is"""
    said = name or (name_shown(resource_list[0]) if len(resource_list) == 1 else '')
    text = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', '-', str(said or '')).strip(' .-')
    return f'{text[:100] or "migration-check-input"}{EXTENSION}'


def kind_label(kind: str) -> str:
    return KIND_LABEL.get(kind, kind)
