"""The apis of packs (doc/dmt_impl_pack.md#the-apis): whatever the main mode hands on as a file is a pack, prepared
and read in the two panels every tool has; a pack locked, checked, copied unlocked. Migration check input
writes and reads its packs through check-input/pack/*, the same container.

    pack/tree                        what the main mode holds, as the tree a pack is prepared from
    pack/export, pack/download       a pack of resources chosen (locked or not): to a path, or for a browser;
                                     or (isYaml) each as a YAML file of its own in a folder, no pack written
    pack/inspect                     what a pack holds against the workspace, and its integrity; nothing written
    pack/import                      what is picked taken in
    pack/lock                        an unlocked pack locked where it lies
    pack/unlocked-copy               an unlocked copy of a locked pack
"""
from __future__ import annotations

import base64
import binascii
import os
from typing import List, Optional, Tuple

from dmt.api.registry import api
from dmt.core.error import conflict, invalid, not_found
from dmt.file.file_external import BACK_WORD, registry_list, side_path
from dmt.file.file_pack import file_write_whole
from dmt.pack.pack_container import EXTENSION, MIME, pack_integrity, pack_lock, pack_unlocked_copy
from dmt.pack.pack_main import main_describe, main_import, main_pack_build, main_tree, pack_file_name
from dmt.util.export_file import export_read, export_write, file_name_check

EXPORT_FOLDER = ('export', 'pack')
FILE_SIZE_MAX = 2 * 1024 * 1024 * 1024


def _bytes_of(path: Optional[str], content: Optional[str], name: Optional[str]) -> Tuple[bytes, str, str]:
    """(bytes, file name, real path) of a file named by its path, or given as its bytes (base64: a browser has no path)"""
    if path:
        real = os.path.realpath(os.path.expanduser(str(path)))
        if not os.path.isfile(real):
            raise not_found(f'there is no file {path}')
        if os.path.getsize(real) > FILE_SIZE_MAX:
            raise invalid(f'{os.path.basename(real)} is larger than a pack may be')
        with open(real, 'rb') as stream:
            return stream.read(), os.path.basename(real), real
    if content is None:
        raise invalid('a pack is named by its path, or given as its content (base64)')
    try:
        return base64.b64decode(str(content), validate=True), str(name or ''), ''
    except (binascii.Error, ValueError):
        raise invalid('the content of a pack is given as base64')


def _target_of(path: str) -> str:
    from dmt.pack.pack_container import pack_path_of
    return pack_path_of(path)


def _write_beside(project, target: str, data: bytes) -> dict:
    """a pack written to a path: a file there before kept beside it as {stem}-back; never over a file open here"""
    if any(os.path.realpath(one['path']) == target for one in registry_list(project)):
        raise conflict(f'{os.path.basename(target)} is open here: close it first, or write the pack to another file')
    back = ''
    if os.path.isfile(target):
        with open(target, 'rb') as stream:
            before = stream.read()
        back = side_path(target, BACK_WORD)
        file_write_whole(back, before)
    file_write_whole(target, data)
    return {'path': target, 'fileName': os.path.basename(target), 'size': len(data), **({'backPath': back} if back else {})}


@api('pack/tree', 'what the main mode holds as the tree a pack is prepared from: a folder a kind (a scope under what holds it), each resource with what it names (needList). toolList: the tools of the build')
def api_tree(ctx, toolList: Optional[List[str]] = None) -> dict:
    return main_tree(ctx.project, toolList)


@api('pack/export', 'resources written as one pack (a zip): exactly those of entryList ([{ type: resource, kind, id, name? }]), in that order, each under the name given; isLocked: the pack locked (the hash of every file kept in it, never changed again); includeSecret (true unless said): the secrets of the connections go with them. To a path, or into the export folder for a browser to download (pack/download). isYaml: no pack is written; each resource is written as a YAML file of its own (its resource file) into the folder at path, under the file name its entry gives (fileName; one made of its name without); a file there already is refused with its name unless isOverwrite')
def api_export(ctx, entryList: List[dict], name: str = '', description: str = '', isLocked: bool = False, path: Optional[str] = None, fileName: Optional[str] = None,
               toolList: Optional[List[str]] = None, includeSecret: bool = True, isYaml: bool = False, isOverwrite: bool = False) -> dict:
    if isYaml:
        from dmt.pack.pack_main import main_yaml_build
        from dmt.pack.pack_yaml import yaml_files_write, yaml_refuse_lock
        yaml_refuse_lock(bool(isLocked))
        built = main_yaml_build(ctx.project, entryList, toolList, bool(includeSecret))
        return {'isYaml': True, 'missingList': built['missingList'], 'entryCount': len(built['builtList']), **yaml_files_write(ctx.project, path, built['builtList'], bool(isOverwrite))}
    built = main_pack_build(ctx.project, entryList, name, description, bool(isLocked), toolList, bool(includeSecret))
    said = {'manifest': built['manifest'], 'missingList': built['missingList'], 'entryCount': len(built['entryList']), 'integrity': pack_integrity(built['data'])}
    if path:
        return {**said, **_write_beside(ctx.project, _target_of(path), built['data'])}
    file_name = file_name_check(fileName, EXTENSION, 'the file name') or pack_file_name(name, built['entryList'])
    export_id = export_write(ctx.project, EXPORT_FOLDER, built['data'], EXTENSION, {'fileName': file_name, 'name': name, 'entryCount': said['entryCount']})
    return {**said, 'exportId': export_id, 'fileName': file_name}


@api('pack/download', 'a pack an export wrote, to download: { fileName, mimeType, base64 }')
def api_download(ctx, exportId: str) -> dict:
    out = export_read(ctx.project, EXPORT_FOLDER, exportId, EXTENSION, f'pack{EXTENSION}', 'the file of that export is gone: export it again')
    return {**out, 'mimeType': MIME}


@api('pack/inspect', 'what a pack holds, nothing written: each entry said against the workspace (new, the same, here and different; why one cannot be taken), what its format refused, and its integrity (a locked pack: whether its files hold). A resource file of a version before packs is said as a pack of one. holder: a scope is said taken into it')
def api_inspect(ctx, path: Optional[str] = None, content: Optional[str] = None, name: Optional[str] = None, toolList: Optional[List[str]] = None, holder: str = '') -> dict:
    data, file_name, real = _bytes_of(path, content, name)
    out = main_describe(ctx.project, data, file_name, toolList, holder)
    open_entry = next((one for one in registry_list(ctx.project) if real and os.path.realpath(one['path']) == real), None)
    # opened as External where it lies (a drop on the window), rather than imported: a pack of the main mode's
    # resources alone, every one of a kind worked on where its file is, of a tool of the mode
    from dmt.file.file_kind import FILE_KIND
    from dmt.pack.pack_main import main_tool_list
    tools = main_tool_list(toolList)
    is_openable = bool(out['entryList']) and not out['refusedList'] and all(
        one.get('type') == 'resource' and (FILE_KIND.get(one.get('kind')) or {}).get('isExternal') and any(tool in (FILE_KIND.get(one.get('kind')) or {}).get('toolList', []) for tool in tools)
        for one in out['entryList'])
    return {**out, 'path': real or None, 'isOpen': bool(open_entry), 'openKey': (open_entry or {}).get('key'), 'isOpenable': is_openable}


@api('pack/import', 'what is picked of a pack taken in (pickList: entry ids, or { type, kind, id }; all without), each under the name given (nameBy: { entry id: name }). A resource here is never replaced: one here and different is taken in beside it. holder: the database or plan a scope is taken into')
def api_import(ctx, path: Optional[str] = None, content: Optional[str] = None, name: Optional[str] = None, pickList: Optional[list] = None, nameBy: Optional[dict] = None,
               holder: str = '', toolList: Optional[List[str]] = None) -> dict:
    data, file_name, _real = _bytes_of(path, content, name)
    return {**main_import(ctx.project, data, file_name, pickList, nameBy, holder, toolList), 'fileName': file_name}


@api('pack/integrity', 'whether a pack is locked, and a locked one whether its files hold (doc/dmt_impl_pack.md#the-check): { isLocked, isIntact, packHash, packHashLocked, lockTime, problemList }', is_project=False)
def api_integrity(ctx, path: Optional[str] = None, content: Optional[str] = None, name: Optional[str] = None) -> dict:
    data, file_name, _real = _bytes_of(path, content, name)
    return {**pack_integrity(data, file_name or 'the pack'), 'fileName': file_name}


@api('pack/lock', 'an unlocked pack locked where it lies: the hash of every file written into it; from then on it is never changed, and never unlocked (only copied unlocked). A pack open here as External is locked from its bar (file/lock)')
def api_lock(ctx, path: str) -> dict:
    data, file_name, real = _bytes_of(path, None, None)
    if any(os.path.realpath(one['path']) == real for one in registry_list(ctx.project)):
        raise conflict(f'{file_name} is open here as External: lock it from its bar (what is not saved is saved first)')
    locked = pack_lock(data, file_name)
    file_write_whole(real, locked)
    return {'path': real, 'fileName': file_name, 'integrity': pack_integrity(locked, file_name)}


@api('pack/unlocked-copy', 'an unlocked copy of a locked pack: the same entries byte for byte, saying which pack it was copied from (copiedFrom: its hash). To targetPath, or into the export folder for a browser to download (pack/download)')
def api_unlocked_copy(ctx, path: Optional[str] = None, content: Optional[str] = None, name: Optional[str] = None, targetPath: Optional[str] = None,
                      fileName: Optional[str] = None) -> dict:
    data, file_name, real = _bytes_of(path, content, name)
    copied, integrity = pack_unlocked_copy(data, file_name or 'the pack')
    said = {'integrityBefore': integrity, 'integrity': pack_integrity(copied)}
    if targetPath:
        target = _target_of(targetPath)
        if real and target == real:
            raise conflict('an unlocked copy is written beside the locked pack, never over it: choose another file')
        return {**said, **_write_beside(ctx.project, target, copied)}
    stem = os.path.splitext(file_name or 'pack.zip')[0]
    out_name = file_name_check(fileName, EXTENSION, 'the file name') or f'{stem} (unlocked){EXTENSION}'
    export_id = export_write(ctx.project, EXPORT_FOLDER, copied, EXTENSION, {'fileName': out_name})
    return {**said, 'exportId': export_id, 'fileName': out_name}
