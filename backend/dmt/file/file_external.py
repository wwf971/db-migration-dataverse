"""A pack opened as External (doc/dmt_impl_file.md#external, doc/dmt_impl_pack.md#opened-as-external): the
resources of a pack worked on where the file is, **the file staying the truth**.

    {file}                 plan.zip         what is saved: written by Save alone
    {stem}-temp{ext}       plan-temp.zip    what is changed and not saved yet: there while there are
                                            changes, written after every call that changed a resource of
                                            it; opened again later (or by another workspace), it is taken up
    {stem}-back{ext}       plan-back.zip    what the file held before the last Save
    {project}/external/{id}.yaml            that the file is open here: where it is, what it holds, the
                                            file and the temp as last read or written (the registry)
    the data folder external/{id}           a folder of the workspace object (item/external/{id}/) where the
                                            items of its resources are while it is open, as an example
                                            instance's items are in example/{instance}: so every store, the
                                            graph, the side panel and every choice take it with no code of
                                            their own

**The file is a pack** (dmt/pack/pack_container.py) of one resource or several, each its resource file as an
entry. **The data folder holds those resources alone**: their main items and the parts their kinds declare
(dmt/file/file_kind.py). What is made from one (a check execution, a migration plan derived from a schema)
is written into your data (WorkspaceObject.put sends it there), so closing the file takes nothing else
away. An External resource may name your data and other files open; an example never relates to it
(dmt/core/isolation.py).

**A locked pack is opened read only**: what is changed of it stays in the workspace, Save refuses, and Save
As writes an unlocked copy (copiedFrom: the hash of the locked pack), which the resources follow from then
on. **A resource file on its own** (dmt.resource/1: what Export writes as YAML files, and what a version
before packs wrote) is opened too, and saved only as a pack (Save As), never written over where it lies.

    file_open(path)                  its resources read into a new data folder (from the temp file when it
                                     holds changes made on the file as it is; a temp made on another
                                     version of the file is put aside as {stem}-temp-stale{ext})
    external_sync()                  after a call that wrote: the temp file of every open file whose data
                                     folder changed, written, or removed when it holds the file again
    file_save(key, path?, isOverwrite?)
                                     the pack written from the data folder (drafts folded in), each entry over
                                     its text before, the pack's name, description and order kept; the file
                                     before kept as {stem}-back{ext}, the temp removed; another path is Save
                                     As, and the resources follow the new file. A file changed on the disk
                                     since it was read is never written over unless asked
    file_lock(key)                   an unlocked pack locked where it lies (saved first), read only from then on
    file_discard(key)                the temp removed, the resources read again from the file
    file_close(key, isDiscarded?)    the data folder taken away and the file forgotten; refused with
                                     changes not saved unless they are thrown away

The workspace object answers them for a key of a resource or of a part of one (is_external, external_of,
external_save, external_discard, external_close, external_sync).
"""
from __future__ import annotations

import hashlib
import os
import shutil
from typing import Dict, List, Optional

from dmt.core.error import DmtError, conflict, invalid, not_found
from dmt.core.workspace_object import PARTITION_EXTERNAL as FOLDER_EXTERNAL, folder_is_external
from dmt.file.file_import import key_for, need_resolve, pack_place
from dmt.file.file_kind import FILE_KIND, TOOL_LABEL, draft_of, kind_declared, part_of, path_of, tool_takes
from dmt.file.file_pack import file_write_whole, pack_build, pack_bytes_build, pack_hash, pack_rekey
from dmt.util.fileio import hash_data
from dmt.util.fileio import yaml_read, yaml_write_atomic
from dmt.util.ids import id_new, time_now

REGISTRY_FOLDER = 'external'
REGISTRY_HEADER = 'a pack opened as External in this workspace (doc/dmt_impl_file.md#external): the file is the truth'
TEMP_WORD = '-temp'
BACK_WORD = '-back'
STALE_WORD = '-temp-stale'
FORMAT_PACK = 'pack'
FORMAT_RESOURCE_FILE = 'resource-file'
# the tools of the main mode: a pack opened there may hold resources of any of them
MAIN_TOOL_LIST = ['migration', 'check', 'sql2fetchxml']


def folder_of_id(file_id: str) -> str:
    return f'{FOLDER_EXTERNAL}/{file_id}'


def id_of_folder(folder) -> str:
    return str(folder or '')[len(FOLDER_EXTERNAL) + 1:] if folder_is_external(folder) else ''


def side_path(path: str, word: str) -> str:
    """the file beside another: plan.zip -> plan-temp.zip"""
    stem, ext = os.path.splitext(path)
    return f'{stem}{word}{ext}'


def _write_guard() -> None:
    from dmt.schema.frontend_object_write import write_guard
    write_guard()


def _bytes_hash(data: bytes) -> str:
    return hashlib.sha1(data).hexdigest()


def _stat_of(path: str) -> Optional[dict]:
    try:
        stat = os.stat(path)
    except OSError:
        return None
    return {'size': stat.st_size, 'mtimeNs': stat.st_mtime_ns}


def _bytes_of(path: str) -> Optional[bytes]:
    try:
        with open(path, 'rb') as stream:
            return stream.read()
    except OSError:
        return None


# ---------- the registry: which files are open here

def _registry_dir(project) -> str:
    return project.path(REGISTRY_FOLDER)


def _entry_norm(entry: dict) -> dict:
    """an entry of the registry as this version keeps it: an entry a version before wrote (one resource file)
    gets the list of its resources"""
    if not isinstance(entry.get('resourceList'), list):
        entry['resourceList'] = [{'kind': entry.get('kind') or '', 'key': entry.get('key') or '', 'keyInFile': entry.get('keyInFile') or entry.get('key') or '',
                                  'name': entry.get('name') or ''}]
        entry['format'] = FORMAT_RESOURCE_FILE
    entry.setdefault('format', FORMAT_PACK)
    return entry


def registry_list(project) -> List[dict]:
    folder = _registry_dir(project)
    try:
        name_list = sorted(name for name in os.listdir(folder) if name.endswith('.yaml'))
    except OSError:
        return []
    out = []
    for name in name_list:
        entry = yaml_read(os.path.join(folder, name), None)
        if isinstance(entry, dict) and entry.get('id') == name[:-5]:
            out.append(_entry_norm(entry))
    return out


def registry_get(project, file_id: str) -> Optional[dict]:
    if not file_id:
        return None
    entry = yaml_read(os.path.join(_registry_dir(project), f'{file_id}.yaml'), None)
    return _entry_norm(entry) if isinstance(entry, dict) and entry.get('id') == file_id else None


def _registry_put(project, entry: dict) -> None:
    _write_guard()
    # the first resource is said as the entry's own too: what a reader of one resource a file asks
    first = (entry.get('resourceList') or [{}])[0]
    entry.update({'kind': first.get('kind') or entry.get('kind') or '', 'key': first.get('key') or entry.get('key') or ''})
    yaml_write_atomic(os.path.join(_registry_dir(project), f'{entry["id"]}.yaml'), entry, header=REGISTRY_HEADER)


def _registry_remove(project, file_id: str) -> None:
    _write_guard()
    try:
        os.remove(os.path.join(_registry_dir(project), f'{file_id}.yaml'))
    except OSError:
        pass


def entry_of_key(project, key: str) -> Optional[dict]:
    """the open file a key of the workspace lies in (a resource's or a part's); None when it lies in none"""
    workspace = project.workspace
    record = workspace.record(key) or workspace.record(str(key or '').split('.', 1)[0])
    folder = (record or {}).get('partition') or ''
    return registry_get(project, id_of_folder(folder)) if folder_is_external(folder) else None


def entry_require(project, key: str) -> dict:
    entry = entry_of_key(project, key)
    if not entry:
        raise not_found(f'{key} lies in no file opened as External')
    return entry


def folder_holds(project, folder: str, key: str) -> bool:
    """whether an item of key belongs into the data folder of an open file: a resource of the file and the
    parts its kind declares (its draft too); what else is written there goes into your data"""
    entry = registry_get(project, id_of_folder(folder))
    if not entry:
        return False
    return any(part_of(one['kind'], one['key'], key, is_draft_taken=True) is not None for one in entry['resourceList'])


def _present(project, entry: dict) -> List[dict]:
    """the resources of the file still in the workspace (one removed while the file is open is gone from it)"""
    return [one for one in entry['resourceList'] if project.workspace.has(one['key'])]


# ---------- the data folder

def _folder_signature(project, folder: str) -> list:
    """what changes when an item of the data folder is written: every item file and list under it"""
    root = project.workspace.folder_dir(folder)
    out = []
    for base, _dir_list, file_list in os.walk(root):
        for name in file_list:
            if name in ('item.yaml', 'item-list.yaml'):
                path = os.path.join(base, name)
                try:
                    stat = os.stat(path)
                except OSError:
                    continue
                out.append([os.path.relpath(path, root), stat.st_mtime_ns, stat.st_size])
    return sorted(out)


def _folder_clear(project, entry: dict) -> None:
    workspace = project.workspace
    workspace.folder_clear(entry['folder'])
    # the run folders of what it holds (a check report's execution as it was): taken away with it
    shutil.rmtree(project.path('run', *entry['folder'].split('/')), ignore_errors=True)
    by_id = dict(workspace.metadata.get('databaseById') or {})
    dropped = [one['key'] for one in entry['resourceList'] if one['kind'] == 'database' and one['key'] in by_id]
    if dropped:
        for key in dropped:
            by_id.pop(key, None)
        workspace.metadata_set({'databaseById': by_id})


def _place_all(project, entry: dict, resource_pack_list: List[dict]) -> None:
    """the resources of a pack read into the data folder of the file (made first), each under its key here"""
    workspace = project.workspace
    from dmt.schema.frontend_object_write import partition_ensure
    writer = workspace.writer()
    partition_ensure(writer.obj, FOLDER_EXTERNAL)
    partition_ensure(writer.obj, entry['folder'])
    workspace.reread(writer)
    # a pack read names each by its key in the file; a temp written here, by its key here
    key_by = {**{one['keyInFile']: one['key'] for one in entry['resourceList']}, **{one['key']: one['key'] for one in entry['resourceList']}}
    for pack in resource_pack_list:
        key = key_by.get(str(pack['key']))
        if key:
            pack_place(project, pack_rekey(pack, key), entry['folder'], key=key)


def _content_hash(project, entry: dict) -> str:
    return hash_data([[one['kind'], one['key'], pack_hash(pack_build(project, one['key'], is_temp=True))] for one in _present(project, entry)])


# ---------- the file read

def _file_read(data: bytes, file_name: str) -> dict:
    """what a file opened holds: { format, resourcePackList, manifest, entryList, integrity, entryBefore }.
    entryBefore: the bytes of each entry of the pack by its path (what Save writes over). Refused, in words,
    when it holds what the main mode does not work on (a resource of the input tool, a thing of a plugin),
    or an entry that does not read: it is imported instead"""
    from dmt.check_input.input_pack import pack_read
    from dmt.pack.pack_container import is_pack, zip_file_list
    read = pack_read(data, file_name)
    if read['resourceList'] or any(one['type'] != 'resource' for one in read['carriedList']):
        raise invalid(f'{file_name} holds things of Migration check input or of a plugin: it is imported, not opened (Import…)')
    if read['refusedList']:
        first = read['refusedList'][0]
        raise invalid(f'{file_name}: {first.get("file")} does not read ({first.get("why")}): import it to take the rest')
    carried = {one['id']: one for one in read['carriedList']}
    ordered = [carried[one] for one in read['entryOrder'] if one in carried]
    if not ordered:
        raise invalid(f'{file_name} holds nothing to open')
    entry_before = dict(zip_file_list(data, file_name)) if is_pack(data) else {}
    return {'format': FORMAT_RESOURCE_FILE if read.get('isResourceFile') else FORMAT_PACK, 'resourcePackList': [one['pack'] for one in ordered],
            'fileByKey': {one['key']: one['file'] for one in ordered}, 'nameByKey': {one['key']: one['name'] for one in ordered},
            'manifest': read['manifest'], 'integrity': read['integrity'], 'entryBefore': entry_before}


def _file_read_path(path: str) -> dict:
    data = _bytes_of(path)
    if data is None:
        raise not_found(f'there is no file {path}')
    return {**_file_read(data, os.path.basename(path)), 'data': data}


# ---------- what is said of an open file

def _is_locked(entry: dict) -> bool:
    return bool((entry.get('integrity') or {}).get('isLocked'))


def _is_read_only(entry: dict) -> bool:
    """nothing is saved into it: a locked pack, or one of kinds read only alone (a report)"""
    return _is_locked(entry) or all((FILE_KIND.get(one['kind']) or {}).get('isReadOnly') for one in entry['resourceList'])


def state_of(project, entry: dict, key: str = '') -> dict:
    """an open file as the app shows it: { id, path, fileName, dir, folder, format, name (of the pack), kind, key,
    resourcePath (of key, else of its first resource), resourceList: [{ kind, key, name, path }], isUnsaved,
    isChangedOnDisk, isMissing, isReadOnly, isLocked, integrity, tempPath, backPath, hasBack, timeOpened,
    timeSaved, toolList }"""
    path = entry['path']
    stat = _stat_of(path)
    is_missing = stat is None
    is_changed = False
    if stat and (stat['size'] != (entry.get('file') or {}).get('size') or stat['mtimeNs'] != (entry.get('file') or {}).get('mtimeNs')):
        data = _bytes_of(path)
        is_changed = data is None or _bytes_hash(data) != (entry.get('file') or {}).get('hash')
    resource_list = []
    for one in entry['resourceList']:
        record = project.workspace.record(one['key'])
        if not record:
            continue
        declared = FILE_KIND.get(one['kind']) or {}
        resource_list.append({'kind': one['kind'], 'kindLabel': declared.get('label') or one['kind'], 'key': one['key'], 'name': record.get('name') or one.get('name') or one['key'],
                              'path': path_of(one['kind'], one['key']) if declared else ''})
    shown = next((one for one in resource_list if key and (one['key'] == key or str(key).startswith(one['key'] + '.'))), resource_list[0] if resource_list else None)
    tool_list = sorted({tool for one in entry['resourceList'] for tool in (FILE_KIND.get(one['kind']) or {}).get('toolList') or []})
    return {'id': entry['id'], 'path': path, 'fileName': os.path.basename(path), 'dir': os.path.dirname(path), 'folder': entry['folder'], 'format': entry['format'],
            'container': 'zip' if entry['format'] == FORMAT_PACK else entry.get('container') or 'yaml', 'packName': entry.get('name') or '',
            'kind': (shown or {}).get('kind') or entry.get('kind') or '', 'kindLabel': (shown or {}).get('kindLabel') or '', 'key': (shown or {}).get('key') or entry.get('key') or '',
            'name': (shown or {}).get('name') or entry.get('name') or '', 'resourcePath': (shown or {}).get('path') or '', 'resourceList': resource_list,
            'isUnsaved': bool(entry.get('temp')), 'isChangedOnDisk': is_changed or is_missing, 'isMissing': is_missing,
            'isReadOnly': _is_read_only(entry), 'isLocked': _is_locked(entry), 'integrity': entry.get('integrity') or {'isLocked': False},
            'isResourceFile': entry['format'] == FORMAT_RESOURCE_FILE, 'tempPath': side_path(path, TEMP_WORD), 'backPath': side_path(path, BACK_WORD),
            'hasBack': os.path.isfile(side_path(path, BACK_WORD)), 'timeOpened': entry.get('timeOpened'), 'timeSaved': entry.get('timeSaved'), 'toolList': tool_list,
            'isDraftKind': any(draft_of(one['kind']) for one in entry['resourceList']), **({'syncError': entry['syncError']} if entry.get('syncError') else {})}


def file_list(project) -> List[dict]:
    """every file open here, synced first"""
    external_sync(project)
    return [state_of(project, entry) for entry in registry_list(project)]


def file_state(project, key: str) -> dict:
    external_sync(project, entry_require(project, key)['id'])
    return state_of(project, entry_require(project, key), key)


# ---------- opening

def _tool_refusal(kind: str, tool_list: List[str]) -> str:
    declared = FILE_KIND.get(kind) or {}
    taker = ', '.join(TOOL_LABEL.get(one, one) for one in declared.get('toolList') or [])
    asking = ' and '.join(TOOL_LABEL.get(one, one) for one in tool_list)
    return f'{asking} does not take a {(declared.get("label") or kind).lower()}: {"open it in " + taker if taker else "no tool takes it"}'


def file_open(project, path: str, tool: str = '', tool_list: Optional[List[str]] = None) -> dict:
    """the resources of a pack opened as External: { ...state, isAlreadyOpen, isRecovered, staleTempPath?,
    needList }. tool_list (or tool): the tools asking (the main mode's), which refuse a kind none of them shows"""
    if not isinstance(path, str) or not path.strip():
        raise invalid('a file is opened by its path')
    real = os.path.realpath(os.path.expanduser(path))
    for entry in registry_list(project):
        if os.path.realpath(entry['path']) == real:
            return {**state_of(project, entry), 'isAlreadyOpen': True, 'isRecovered': False, 'needList': []}
    read = _file_read_path(real)
    tools = list(tool_list or ([tool] if tool else []))
    for pack in read['resourcePackList']:
        declared = kind_declared(pack['kind'])
        if not declared.get('isExternal'):
            raise invalid(f'a {declared["label"].lower()} is not opened as External: import it')
        if tools and not any(tool_takes(pack['kind'], one) for one in tools):
            raise invalid(_tool_refusal(pack['kind'], tools))
    _write_guard()
    file_id = id_new()
    resource_list, taken = [], set()
    for pack in read['resourcePackList']:
        key = key_for(project, pack)
        while key in taken:
            key = id_new()
        taken.add(key)
        resource_list.append({'kind': pack['kind'], 'key': key, 'keyInFile': str(pack['key']), 'name': read['nameByKey'].get(pack['key']) or pack.get('name') or '',
                              'file': read['fileByKey'].get(pack['key']) or ''})
    manifest = read['manifest']
    entry = {'id': file_id, 'path': real, 'format': read['format'], 'name': manifest.get('name') or '', 'description': manifest.get('description') or '',
             'resourceList': resource_list, 'integrity': read['integrity'], 'folder': folder_of_id(file_id), 'timeOpened': time_now(), 'timeSaved': None,
             'file': {'hash': _bytes_hash(read['data']), **(_stat_of(real) or {})}, 'temp': None, 'signature': None,
             **({'container': 'zip' if read['data'][:2] == b'PK' else 'yaml'} if read['format'] == FORMAT_RESOURCE_FILE else {})}
    # the registry first: the data folder holds what the file says from its first item on
    _registry_put(project, entry)
    out_extra: Dict[str, object] = {'isRecovered': False}
    try:
        _place_all(project, entry, read['resourcePackList'])
        entry['contentHash'] = _content_hash(project, entry)
        temp = side_path(real, TEMP_WORD)
        if os.path.isfile(temp):
            taken_up = False
            try:
                temp_read = _file_read_path(temp)
                base = ((temp_read['manifest'].get('base') or {}) if temp_read['format'] == FORMAT_PACK
                        else (temp_read['resourcePackList'][0].get('base') or {})).get('hash')
                if base == entry['file']['hash'] and {one['kind'] for one in temp_read['resourcePackList']} <= {one['kind'] for one in resource_list}:
                    _folder_clear(project, entry)
                    _place_all(project, entry, temp_read['resourcePackList'])
                    taken_up = True
            except DmtError:
                taken_up = False
            if taken_up:
                out_extra['isRecovered'] = True
            else:
                stale = side_path(real, STALE_WORD)
                os.replace(temp, stale)
                out_extra['staleTempPath'] = stale
        entry['signature'] = None
        _registry_put(project, entry)
        external_sync(project, file_id)
    except Exception as error:
        try:
            _folder_clear(project, entry)
        except Exception:
            pass
        _registry_remove(project, file_id)
        if isinstance(error, DmtError) and 'example data is isolated' in error.message:
            raise invalid(f'{error.message}. A file opened as External relates to your data only: import it instead (it then joins the example)')
        raise
    need_list: List[dict] = []
    for pack in read['resourcePackList']:
        for one in need_resolve(project, pack):
            if one['key'] not in {each['keyInFile'] for each in resource_list} and all(one['key'] != each['key'] for each in need_list):
                need_list.append(one)
    return {**state_of(project, registry_get(project, file_id)), 'isAlreadyOpen': False, **out_extra, 'needList': need_list}


# ---------- the pack as it is now

def _draft_fold(project, kind: str, key: str) -> None:
    """what a draft holds written into the main item (in place) and the draft emptied, as the kind's own
    Save does (a check plan's): so the file, the folder and the temp say one thing"""
    draft = draft_of(kind)
    workspace = project.workspace
    if not draft or not workspace.has(key + draft):
        return
    data = workspace.data_copy(key + draft)
    document = (data or {}).get('document') if isinstance(data, dict) else None
    if not isinstance(document, dict):
        return
    record = workspace.record(key)
    from dmt.file.file_pack import _item_lang
    workspace.put(kind, key, document, lang=_item_lang(workspace, key), name=str(document.get('name') or (record or {}).get('name') or key),
                  path_list=list((record or {}).get('pathList') or []), note='saved into its file', mode='in-place')
    draft_record = workspace.record(key + draft)
    workspace.put(draft_record['kind'], key + draft, {**data, 'base': workspace.version_head(key), 'time': time_now(), 'document': None},
                  lang=_item_lang(workspace, key + draft), path_list=[], note='saved into its file', mode='in-place')


def _pack_now(project, entry: dict, is_temp: bool, before: Optional[bytes] = None, base_hash: Optional[str] = None, copied_from: Optional[dict] = None) -> bytes:
    """the pack of what the file's resources are now: each its resource file (over its text in the pack before:
    before), the pack's name, description and order kept. is_temp: drafts as they are (the temp file, saying
    the file it was made on: base_hash)"""
    from dmt.check_input.input_pack import pack_bytes
    from dmt.pack.pack_container import is_pack, zip_file_list
    from dmt.pack.pack_entry import TYPE_RESOURCE, resource_file_name
    entry_before = dict(zip_file_list(before)) if before is not None and is_pack(before) else {}
    file_list, listed = [], []
    for one in _present(project, entry):
        pack = pack_build(project, one['key'], is_temp=is_temp)
        said = one.get('file') or ''
        container = 'zip' if pack.get('fileList') else ('zip' if said.endswith('.zip') else 'yaml' if said.endswith('.yaml') else FILE_KIND[one['kind']]['container'])
        name = resource_file_name(one['kind'], one['key'], container)
        data, _kept = pack_bytes_build(pack, container, entry_before.get(said) or entry_before.get(name))
        file_list.append({'file': name, 'data': data})
        listed.append({'type': TYPE_RESOURCE, 'kind': one['kind'], 'id': one['key'], 'name': pack.get('name') or one['key'], 'file': name})
    if not listed:
        raise conflict(f'{os.path.basename(entry["path"])} holds nothing any more: every resource of it was removed here; close it')
    data, _manifest = pack_bytes([], entry.get('name') or '', entry.get('description') or '', file_list, listed, False)
    if base_hash is not None or copied_from is not None:
        # the temp says the file it was made on; an unlocked copy, the locked pack it was copied from
        from dmt.pack.pack_container import MANIFEST_NAME, manifest_of, pack_zip_write
        manifest = manifest_of(data)['manifest']
        if base_hash is not None:
            manifest['base'] = {'hash': base_hash}
        if copied_from is not None:
            manifest['copiedFrom'] = copied_from
        data = pack_zip_write(manifest, [(name, one) for name, one in zip_file_list(data) if name != MANIFEST_NAME])
    return data


# ---------- after a write: the temp file

def external_sync(project, file_id: str = '') -> None:
    """the temp file of every open file (or of one) whose data folder changed since: written with what
    the folder holds, or removed when it holds what the file holds. A failure is said by the file
    (syncError), never by the call that wrote"""
    for entry in registry_list(project):
        if file_id and entry['id'] != file_id:
            continue
        try:
            _sync_one(project, entry)
        except Exception as error:
            entry['syncError'] = f'{type(error).__name__}: {error}'
            try:
                _registry_put(project, entry)
            except Exception:
                pass


def _sync_one(project, entry: dict) -> None:
    signature = _folder_signature(project, entry['folder'])
    if signature == entry.get('signature') and not entry.get('syncError'):
        return
    temp_path = side_path(entry['path'], TEMP_WORD)
    if not _present(project, entry):
        # every resource was removed while the file was open: the file says what they were, nothing to keep
        entry.update({'signature': signature, 'temp': None})
        entry.pop('syncError', None)
        _registry_put(project, entry)
        return
    content = _content_hash(project, entry)
    if content == entry.get('contentHash'):
        if os.path.isfile(temp_path):
            _write_guard()
            os.remove(temp_path)
        entry['temp'] = None
    elif (entry.get('temp') or {}).get('hash') != content or not os.path.isfile(temp_path):
        _write_guard()
        if entry['format'] == FORMAT_PACK:
            data = _pack_now(project, entry, True, _bytes_of(temp_path) or _bytes_of(entry['path']), base_hash=(entry.get('file') or {}).get('hash'))
            file_write_whole(temp_path, data)
        else:
            # a resource file of a version before: its temp in its own format, as that version kept it
            one = _present(project, entry)[0]
            pack = pack_build(project, one['key'], is_temp=True)
            data, _kept = pack_bytes_build({**pack, 'base': {'hash': (entry.get('file') or {}).get('hash')}}, entry.get('container') or 'yaml',
                                           _bytes_of(temp_path) or _bytes_of(entry['path']))
            file_write_whole(temp_path, data)
        entry['temp'] = {'hash': content, 'time': time_now()}
    entry['signature'] = signature
    entry.pop('syncError', None)
    _registry_put(project, entry)


# ---------- saving, locking, discarding, closing

def file_save(project, key: str, path: Optional[str] = None, container: Optional[str] = None, is_overwrite: bool = False) -> dict:
    """the pack of an open file written from what its resources are now: { ...state, backPath? }. path: Save As
    (an unlocked pack; of a locked one, an unlocked copy saying what it was copied from), the resources following
    that file from then on. container: of the earlier api, a pack is a zip whatever it says"""
    from dmt.pack.pack_container import pack_path_of
    entry = entry_require(project, key)
    external_sync(project, entry['id'])
    entry = registry_get(project, entry['id'])
    state = state_of(project, entry)
    target = pack_path_of(path) if path else entry['path']
    is_same = target == os.path.realpath(entry['path'])
    if is_same and _is_locked(entry):
        raise conflict(f'{state["fileName"]} is a locked pack: it is never changed. Make an unlocked copy of it (Save as…) to keep what is changed here')
    if is_same and entry['format'] == FORMAT_RESOURCE_FILE:
        raise conflict(f'{state["fileName"]} is a resource file on its own, not a pack: save it as a pack (Save as…), and the resource follows the pack')
    if is_same and all((FILE_KIND.get(one['kind']) or {}).get('isReadOnly') for one in entry['resourceList']):
        raise conflict(f'{state["fileName"]} holds what is read only: nothing of it is changed here, so there is nothing to save into it; save it as another file to write a copy')
    if is_same and state['isChangedOnDisk'] and not state['isMissing'] and not is_overwrite:
        raise conflict(f'{state["fileName"]} changed on the disk since it was read here: discard to read it again (what is not saved is lost), '
                       f'or save over it (isOverwrite), or save as another file')
    for other in registry_list(project):
        if other['id'] != entry['id'] and os.path.realpath(other['path']) == target:
            raise conflict(f'{os.path.basename(target)} is open here as another file: close it first, or save as another file')
    _write_guard()
    for one in _present(project, entry):
        _draft_fold(project, one['kind'], one['key'])
    integrity = entry.get('integrity') or {}
    copied_from = ({'packHash': integrity.get('packHashLocked') or integrity.get('packHash'), 'name': entry.get('name') or '', 'lockTime': integrity.get('lockTime'),
                    **({} if integrity.get('isIntact') else {'isIntact': False})} if integrity.get('isLocked') and not is_same else None)
    before = _bytes_of(target)
    data = _pack_now(project, entry, False, before if before is not None else _bytes_of(entry['path']), copied_from=copied_from)
    back = ''
    if before is not None:
        back = side_path(target, BACK_WORD)
        file_write_whole(back, before)
    file_write_whole(target, data)
    temp_old = side_path(entry['path'], TEMP_WORD)
    if os.path.isfile(temp_old):
        os.remove(temp_old)
    from dmt.pack.pack_container import pack_integrity
    entry.update({'path': target, 'format': FORMAT_PACK, 'file': {'hash': _bytes_hash(data), **(_stat_of(target) or {})}, 'temp': None, 'timeSaved': time_now(),
                  'integrity': pack_integrity(data, os.path.basename(target)), 'contentHash': _content_hash(project, entry), 'signature': _folder_signature(project, entry['folder'])})
    entry.pop('container', None)
    entry.pop('syncError', None)
    entry['resourceList'] = [{**one, 'keyInFile': one['key'], 'file': ''} for one in entry['resourceList'] if project.workspace.has(one['key'])]
    _registry_put(project, entry)
    return {**state_of(project, entry, key), 'isKept': True, 'why': '', 'isCommentLost': False, **({'backPath': back} if back else {})}


def file_lock(project, key: str) -> dict:
    """the pack of an open file locked where it lies: what is not saved saved first, then the hash of every
    file written into it; read only from then on, never unlocked (doc/dmt_impl_pack.md#a-locked-pack)"""
    from dmt.pack.pack_container import pack_integrity, pack_lock
    entry = entry_require(project, key)
    if _is_locked(entry):
        raise conflict(f'{os.path.basename(entry["path"])} is locked already')
    if entry.get('temp') or entry['format'] == FORMAT_RESOURCE_FILE:
        file_save(project, key)
        entry = entry_require(project, key)
    elif state_of(project, entry)['isChangedOnDisk']:
        raise conflict(f'{os.path.basename(entry["path"])} changed on the disk since it was read here: read it again first, then lock it')
    _write_guard()
    data = _bytes_of(entry['path'])
    locked = pack_lock(data, os.path.basename(entry['path']))
    file_write_whole(entry['path'], locked)
    entry.update({'file': {'hash': _bytes_hash(locked), **(_stat_of(entry['path']) or {})}, 'integrity': pack_integrity(locked, os.path.basename(entry['path']))})
    _registry_put(project, entry)
    return state_of(project, entry, key)


def file_discard(project, key: str) -> dict:
    """what is not saved thrown away: the temp removed, the resources read again from the file as it is now
    (also what a file changed on the disk is read again by)"""
    entry = entry_require(project, key)
    if not os.path.isfile(entry['path']):
        raise conflict(f'{os.path.basename(entry["path"])} is gone from the disk: save as another file to keep what is open, or close it')
    _write_guard()
    read = _file_read_path(entry['path'])
    by_file = {one['keyInFile']: one for one in entry['resourceList']}
    if any(str(pack['key']) not in by_file or by_file[str(pack['key'])]['kind'] != pack['kind'] for pack in read['resourcePackList']):
        raise conflict(f'{os.path.basename(entry["path"])} holds other resources now: close it and open it again')
    temp = side_path(entry['path'], TEMP_WORD)
    if os.path.isfile(temp):
        os.remove(temp)
    _folder_clear(project, entry)
    entry.update({'file': {'hash': _bytes_hash(read['data']), **(_stat_of(entry['path']) or {})}, 'temp': None, 'integrity': read['integrity'],
                  'name': read['manifest'].get('name') or entry.get('name') or ''})
    _place_all(project, entry, read['resourcePackList'])
    entry.update({'contentHash': _content_hash(project, entry), 'signature': _folder_signature(project, entry['folder'])})
    entry.pop('syncError', None)
    _registry_put(project, entry)
    return state_of(project, entry, key)


def file_close(project, key: str, is_discarded: bool = False) -> dict:
    """the file forgotten here, its data folder taken away; with changes not saved, refused unless they
    are thrown away (isDiscarded: the temp removed too). Answers what it was: { id, path, kind, key, resourceList }"""
    entry = entry_require(project, key)
    external_sync(project, entry['id'])
    entry = registry_get(project, entry['id'])
    if entry.get('temp') and not is_discarded:
        raise conflict(f'{os.path.basename(entry["path"])} has changes not saved: save them, or close it throwing them away (isDiscarded)')
    _write_guard()
    temp = side_path(entry['path'], TEMP_WORD)
    if is_discarded and os.path.isfile(temp):
        os.remove(temp)
    _folder_clear(project, entry)
    _registry_remove(project, entry['id'])
    return {'id': entry['id'], 'path': entry['path'], 'kind': entry['kind'], 'key': entry['key'], 'resourceList': entry['resourceList']}
