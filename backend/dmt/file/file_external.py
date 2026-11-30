"""A file opened as External (doc/dmt_impl_file.md#external): the resource of a file worked on where the
file is, **the file staying the truth**.

    {file}                 plan.yaml        what is saved: written by Save alone
    {stem}-temp{ext}       plan-temp.yaml   what is changed and not saved yet: there while there are
                                            changes, written after every call that changed the resource;
                                            opened again later (or by another workspace), it is taken up
    {stem}-back{ext}       plan-back.yaml   what the file held before the last Save
    {project}/external/{id}.yaml            that the file is open here: where it is, what it holds, the
                                            file and the temp as last read or written (the registry)
    the data folder external/{id}           a folder of the workspace object (item/external/{id}/) where its
                                            items are while it is open, as an example instance's items are
                                            in example/{instance}: so every store, the graph, the side panel
                                            and every choice take it with no code of their own

**The data folder holds the resource of the file alone**: its main item and the parts its kind declares
(dmt/file/file_kind.py). What is made from it (a check execution, a migration plan derived from a
schema) is written into your data (WorkspaceObject.put sends it there), so closing the file takes
nothing else away. An External resource may name your data and other files open; an example never
relates to it (dmt/core/isolation.py).

    file_open(path)                  its items read into a new data folder (from the temp file when it
                                     holds changes made on the file as it is; a temp made on another
                                     version of the file is put aside as {stem}-temp-stale{ext})
    external_sync()                  after a call that wrote: the temp file of every open file whose data
                                     folder changed, written, or removed when it holds the file again
    file_save(key, path?, container?, isOverwrite?)
                                     the file written from the data folder (a draft folded in), the file
                                     before kept as {stem}-back{ext}, the temp removed; another path is
                                     Save As, and the resource follows the new file. A file changed on the
                                     disk since it was read is never written over unless asked
    file_discard(key)                the temp removed, the items read again from the file
    file_close(key, isDiscarded?)    the data folder taken away and the file forgotten; refused with
                                     changes not saved unless they are thrown away

The workspace object answers them for a key of the resource or of a part of it (is_external,
external_of, external_save, external_discard, external_close, external_sync).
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
from dmt.file.file_pack import (container_check, extension_of, file_write_whole, pack_build, pack_bytes_build, pack_from_bytes, pack_hash, pack_read,
                                pack_rekey)
from dmt.util.fileio import yaml_read, yaml_write_atomic
from dmt.util.ids import id_new, time_now

REGISTRY_FOLDER = 'external'
REGISTRY_HEADER = 'a file opened as External in this workspace (doc/dmt_impl_file.md#external): the file is the truth'
TEMP_WORD = '-temp'
BACK_WORD = '-back'
STALE_WORD = '-temp-stale'


def folder_of_id(file_id: str) -> str:
    return f'{FOLDER_EXTERNAL}/{file_id}'


def id_of_folder(folder) -> str:
    return str(folder or '')[len(FOLDER_EXTERNAL) + 1:] if folder_is_external(folder) else ''


def side_path(path: str, word: str) -> str:
    """the file beside another: plan.yaml -> plan-temp.yaml"""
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


# ---------- the registry: which files are open here

def _registry_dir(project) -> str:
    return project.path(REGISTRY_FOLDER)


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
            out.append(entry)
    return out


def registry_get(project, file_id: str) -> Optional[dict]:
    if not file_id:
        return None
    entry = yaml_read(os.path.join(_registry_dir(project), f'{file_id}.yaml'), None)
    return entry if isinstance(entry, dict) and entry.get('id') == file_id else None


def _registry_put(project, entry: dict) -> None:
    _write_guard()
    yaml_write_atomic(os.path.join(_registry_dir(project), f'{entry["id"]}.yaml'), entry, header=REGISTRY_HEADER)


def _registry_remove(project, file_id: str) -> None:
    _write_guard()
    try:
        os.remove(os.path.join(_registry_dir(project), f'{file_id}.yaml'))
    except OSError:
        pass


def entry_of_key(project, key: str) -> Optional[dict]:
    """the open file a key of the workspace lies in (the resource's or a part's); None when it lies in none"""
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
    """whether an item of key belongs into the data folder of an open file: the resource of the file
    and the parts its kind declares (its draft too); what else is written there goes into your data"""
    entry = registry_get(project, id_of_folder(folder))
    if not entry:
        return False
    return part_of(entry['kind'], entry['key'], key, is_draft_taken=True) is not None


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
    if entry.get('kind') == 'database':
        by_id = dict(workspace.metadata.get('databaseById') or {})
        if by_id.pop(entry['key'], None) is not None:
            workspace.metadata_set({'databaseById': by_id})


def _place(project, pack: dict, entry: dict) -> None:
    """the items of a pack read into the data folder of the file (made first)"""
    workspace = project.workspace
    from dmt.schema.frontend_object_write import partition_ensure
    writer = workspace.writer()
    partition_ensure(writer.obj, FOLDER_EXTERNAL)
    partition_ensure(writer.obj, entry['folder'])
    workspace.reread(writer)
    pack_place(project, pack_rekey(pack, entry['key']), entry['folder'], key=entry['key'])


def _content_hash(project, entry: dict) -> str:
    return pack_hash(pack_build(project, entry['key'], is_temp=True))


# ---------- what is said of an open file

def state_of(project, entry: dict) -> dict:
    """an open file as the app shows it: { id, path, fileName, folder, container, kind, kindLabel, key,
    name, resourcePath, isUnsaved, isChangedOnDisk, isMissing, tempPath, backPath, hasBack, timeOpened,
    timeSaved, toolList }"""
    path = entry['path']
    stat = _stat_of(path)
    is_missing = stat is None
    is_changed = False
    if stat and (stat['size'] != (entry.get('file') or {}).get('size') or stat['mtimeNs'] != (entry.get('file') or {}).get('mtimeNs')):
        try:
            with open(path, 'rb') as stream:
                is_changed = _bytes_hash(stream.read()) != (entry.get('file') or {}).get('hash')
        except OSError:
            is_changed = True
    record = project.workspace.record(entry['key'])
    declared = FILE_KIND.get(entry['kind']) or {}
    return {'id': entry['id'], 'path': path, 'fileName': os.path.basename(path), 'dir': os.path.dirname(path), 'folder': entry['folder'], 'container': entry['container'],
            'kind': entry['kind'], 'kindLabel': declared.get('label') or entry['kind'], 'key': entry['key'], 'name': (record or {}).get('name') or entry.get('name') or entry['key'],
            'resourcePath': path_of(entry['kind'], entry['key']) if declared else '', 'isUnsaved': bool(entry.get('temp')), 'isChangedOnDisk': is_changed or is_missing,
            'isMissing': is_missing, 'tempPath': side_path(path, TEMP_WORD), 'backPath': side_path(path, BACK_WORD), 'hasBack': os.path.isfile(side_path(path, BACK_WORD)),
            'timeOpened': entry.get('timeOpened'), 'timeSaved': entry.get('timeSaved'), 'toolList': list(declared.get('toolList') or []),
            'isDraftKind': bool(draft_of(entry['kind'])), 'isReadOnly': bool(declared.get('isReadOnly')),
            **({'syncError': entry['syncError']} if entry.get('syncError') else {})}


def file_list(project) -> List[dict]:
    """every file open here, synced first"""
    external_sync(project)
    return [state_of(project, entry) for entry in registry_list(project)]


def file_state(project, key: str) -> dict:
    external_sync(project, entry_require(project, key)['id'])
    return state_of(project, entry_require(project, key))


# ---------- opening

def _tool_refusal(kind: str, tool: str) -> str:
    declared = FILE_KIND.get(kind) or {}
    taker = ', '.join(TOOL_LABEL.get(one, one) for one in declared.get('toolList') or [])
    return (f'{TOOL_LABEL.get(tool, tool)} does not take a {(declared.get("label") or kind).lower()}: '
            f'{"open it in " + taker if taker else "no tool takes it"}')


def file_open(project, path: str, tool: str = '') -> dict:
    """the resource of a file opened as External: { ...state, isAlreadyOpen, isRecovered, staleTempPath?,
    needList }. tool: the tool asking, which refuses a kind it does not show"""
    if not isinstance(path, str) or not path.strip():
        raise invalid('a file is opened by its path')
    real = os.path.realpath(os.path.expanduser(path))
    for entry in registry_list(project):
        if os.path.realpath(entry['path']) == real:
            return {**state_of(project, entry), 'isAlreadyOpen': True, 'isRecovered': False, 'needList': []}
    pack, container, data = pack_read(real)
    kind = pack['kind']
    declared = kind_declared(kind)
    if not declared.get('isExternal'):
        raise invalid(f'a {declared["label"].lower()} is not opened as External: import it')
    if tool and not tool_takes(kind, tool):
        raise invalid(_tool_refusal(kind, tool))
    _write_guard()
    file_id = id_new()
    entry = {'id': file_id, 'path': real, 'container': container, 'kind': kind, 'key': key_for(project, pack), 'keyInFile': pack['key'], 'name': pack.get('name') or '',
             'folder': folder_of_id(file_id), 'timeOpened': time_now(), 'timeSaved': None,
             'file': {'hash': _bytes_hash(data), **(_stat_of(real) or {})}, 'temp': None, 'signature': None}
    # the registry first: the data folder holds what the file says from its first item on
    _registry_put(project, entry)
    out_extra: Dict[str, object] = {'isRecovered': False}
    try:
        _place(project, pack, entry)
        entry['contentHash'] = _content_hash(project, entry)
        temp = side_path(real, TEMP_WORD)
        if os.path.isfile(temp):
            try:
                with open(temp, 'rb') as stream:
                    temp_pack, _temp_container = pack_from_bytes(stream.read(), f'the file {os.path.basename(temp)}')
            except Exception:
                temp_pack = None
            if temp_pack and (temp_pack.get('base') or {}).get('hash') == entry['file']['hash'] and temp_pack.get('kind') == kind:
                _folder_clear(project, entry)
                _place(project, temp_pack, entry)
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
    return {**state_of(project, registry_get(project, file_id)), 'isAlreadyOpen': False, **out_extra, 'needList': need_resolve(project, pack)}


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
    if not project.workspace.has(entry['key']):
        # the resource was removed while the file was open: the file says what it was, nothing to keep
        entry.update({'signature': signature, 'temp': None})
        entry.pop('syncError', None)
        _registry_put(project, entry)
        return
    temp_path = side_path(entry['path'], TEMP_WORD)
    pack = pack_build(project, entry['key'], is_temp=True)
    content = pack_hash(pack)
    if content == entry.get('contentHash'):
        if os.path.isfile(temp_path):
            _write_guard()
            os.remove(temp_path)
        entry['temp'] = None
    elif (entry.get('temp') or {}).get('hash') != content or not os.path.isfile(temp_path):
        _write_guard()
        before = _bytes_of(temp_path) or _bytes_of(entry['path'])
        data, _kept = pack_bytes_build({**pack, 'base': {'hash': (entry.get('file') or {}).get('hash')}}, entry['container'], before)
        file_write_whole(temp_path, data)
        entry['temp'] = {'hash': content, 'time': time_now()}
    entry['signature'] = signature
    entry.pop('syncError', None)
    _registry_put(project, entry)


def _bytes_of(path: str) -> Optional[bytes]:
    try:
        with open(path, 'rb') as stream:
            return stream.read()
    except OSError:
        return None


# ---------- saving, discarding, closing

def _draft_fold(project, entry: dict) -> None:
    """what a draft holds written into the main item (in place) and the draft emptied, as the kind's own
    Save does (a check plan's): so the file, the folder and the temp say one thing"""
    draft = draft_of(entry['kind'])
    workspace = project.workspace
    key = entry['key']
    if not draft or not workspace.has(key + draft):
        return
    data = workspace.data_copy(key + draft)
    document = (data or {}).get('document') if isinstance(data, dict) else None
    if not isinstance(document, dict):
        return
    record = workspace.record(key)
    from dmt.file.file_pack import _item_lang
    workspace.put(entry['kind'], key, document, lang=_item_lang(workspace, key), name=str(document.get('name') or (record or {}).get('name') or key),
                  path_list=list((record or {}).get('pathList') or []), note='saved into its file', mode='in-place')
    draft_record = workspace.record(key + draft)
    workspace.put(draft_record['kind'], key + draft, {**data, 'base': workspace.version_head(key), 'time': time_now(), 'document': None},
                  lang=_item_lang(workspace, key + draft), path_list=[], note='saved into its file', mode='in-place')


def file_save(project, key: str, path: Optional[str] = None, container: Optional[str] = None, is_overwrite: bool = False) -> dict:
    """the file of an open resource written from what it is now: { ...state, isKept, why, backPath? }.
    path: Save As (the resource follows that file from then on)"""
    entry = entry_require(project, key)
    external_sync(project, entry['id'])
    entry = registry_get(project, entry['id'])
    state = state_of(project, entry)
    target = os.path.realpath(os.path.expanduser(path)) if path else entry['path']
    is_same = target == os.path.realpath(entry['path'])
    if is_same and state['isChangedOnDisk'] and not state['isMissing'] and not is_overwrite:
        raise conflict(f'{state["fileName"]} changed on the disk since it was read here: discard to read it again (what is not saved is lost), '
                       f'or save over it (isOverwrite), or save as another file')
    for other in registry_list(project):
        if other['id'] != entry['id'] and os.path.realpath(other['path']) == target:
            raise conflict(f'{os.path.basename(target)} is open here as another resource: close it first, or save as another file')
    if is_same and (FILE_KIND.get(entry['kind']) or {}).get('isReadOnly'):
        raise conflict(f'a {(FILE_KIND[entry["kind"]]["label"]).lower()} is read only: nothing of it is changed here, so there is nothing to save into '
                       f'{state["fileName"]}; save it as another file to write a copy')
    container_now = container_check(container, target if path else '', entry['kind']) if (container or path) else entry['container']
    if path and not os.path.splitext(target)[1]:
        target += extension_of(container_now)
    _write_guard()
    _draft_fold(project, entry)
    pack = pack_build(project, entry['key'], is_temp=False)
    before = _bytes_of(target)
    data, kept = pack_bytes_build(pack, container_now, before if container_now == container_of_bytes(before) else None)
    back = ''
    if before is not None:
        back = side_path(target, BACK_WORD)
        file_write_whole(back, before)
    file_write_whole(target, data)
    temp_old = side_path(entry['path'], TEMP_WORD)
    if os.path.isfile(temp_old):
        os.remove(temp_old)
    entry.update({'path': target, 'container': container_now, 'file': {'hash': _bytes_hash(data), **(_stat_of(target) or {})}, 'temp': None, 'timeSaved': time_now(),
                  'contentHash': _content_hash(project, entry), 'signature': _folder_signature(project, entry['folder'])})
    entry.pop('syncError', None)
    _registry_put(project, entry)
    return {**state_of(project, entry), 'isKept': kept['isKept'], 'why': kept['why'], 'isCommentLost': kept['isCommentLost'], **({'backPath': back} if back else {})}


def container_of_bytes(data: Optional[bytes]) -> Optional[str]:
    if data is None:
        return None
    from dmt.file.file_pack import container_of
    return container_of('', data)


def file_discard(project, key: str) -> dict:
    """what is not saved thrown away: the temp removed, the items read again from the file as it is now
    (also what a file changed on the disk is read again by)"""
    entry = entry_require(project, key)
    if not os.path.isfile(entry['path']):
        raise conflict(f'{os.path.basename(entry["path"])} is gone from the disk: save as another file to keep what is open, or close it')
    _write_guard()
    pack, container, data = pack_read(entry['path'])
    if pack['kind'] != entry['kind']:
        raise conflict(f'{os.path.basename(entry["path"])} holds a {pack["kind"]} now, not a {entry["kind"]}: close it and open it again')
    temp = side_path(entry['path'], TEMP_WORD)
    if os.path.isfile(temp):
        os.remove(temp)
    _folder_clear(project, entry)
    entry.update({'container': container, 'file': {'hash': _bytes_hash(data), **(_stat_of(entry['path']) or {})}, 'temp': None})
    _place(project, pack, entry)
    entry.update({'contentHash': _content_hash(project, entry), 'signature': _folder_signature(project, entry['folder'])})
    entry.pop('syncError', None)
    _registry_put(project, entry)
    return state_of(project, entry)


def file_close(project, key: str, is_discarded: bool = False) -> dict:
    """the file forgotten here, its data folder taken away; with changes not saved, refused unless they
    are thrown away (isDiscarded: the temp removed too). Answers what it was: { id, path, kind, key }"""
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
    return {'id': entry['id'], 'path': entry['path'], 'kind': entry['kind'], 'key': entry['key']}
