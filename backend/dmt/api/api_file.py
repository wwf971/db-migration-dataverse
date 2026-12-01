"""The apis of resource files (doc/dmt_impl_file.md#the-apis): a resource written as a file, read from
one, or worked on where the file is (External).

    file/kind/list                  the kinds a file may hold, the tools taking each
    file/inspect                    what a file holds and which tools take it, nothing written
    file/export, file/download      a resource written as a file (to a path; or for a browser to download)
    file/import                     a copy of the resource of a file in the workspace (of a held kind, a
                                    scope: into the holder named)
    file/open, file/list, file/get  a file opened as External; those open; one of them
    file/save, file/discard, file/close
"""
from __future__ import annotations

import os
from typing import Optional

from dmt.api.registry import api
from dmt.core.error import conflict, invalid, not_found
from dmt.file.file_external import file_close, file_discard, file_list, file_open, file_save, file_state, registry_list, side_path, BACK_WORD
from dmt.file.file_import import need_resolve, pack_import
from dmt.file.file_kind import FILE_KIND, HELD_IMPORT, TOOL_LABEL, TOOL_LIST, kind_declared, kind_list, tool_takes
from dmt.file.file_pack import (container_check, extension_of, file_write_whole, pack_build, pack_bytes_build, pack_of_source)
from dmt.util.export_file import export_read, export_write, file_name_check

EXPORT_FOLDER = ('export', 'resource')
MIME_BY_CONTAINER = {'yaml': 'application/yaml', 'zip': 'application/zip'}


_pack_of = pack_of_source


@api('file/kind/list', 'the kinds of resource a file may hold, the tools taking each', is_project=False)
def kind_list_api(ctx) -> dict:
    return {'kindList': kind_list(), 'toolList': [{'id': one, 'label': TOOL_LABEL[one]} for one in TOOL_LIST]}


@api('file/inspect', 'what a file holds (its kind, name, items, what it names and whether it is found here) and which tools take it')
def inspect(ctx, path: Optional[str] = None, content: Optional[str] = None, name: Optional[str] = None, tool: Optional[str] = None) -> dict:
    pack, container, file_name, real = _pack_of(path, content, name)
    declared = kind_declared(pack['kind'])
    open_entry = next((one for one in registry_list(ctx.project) if real and os.path.realpath(one['path']) == real), None)
    out = {'fileName': file_name, 'path': real or None, 'container': container, 'kind': pack['kind'], 'kindLabel': declared['label'], 'name': pack.get('name') or '',
           'key': pack.get('key'), 'toolList': list(declared['toolList']), 'isExternalKind': bool(declared.get('isExternal')), 'written': pack.get('written') or {},
           'itemList': [{'part': one['part'], 'kind': one['kind'], 'name': one.get('name') or ''} for one in pack['itemList']],
           'needList': need_resolve(ctx.project, pack), 'isOpen': bool(open_entry), 'openKey': (open_entry or {}).get('key'),
           'isKeyTaken': bool(pack.get('key')) and ctx.project.workspace.has(str(pack.get('key')))}
    if declared.get('heldUnder'):
        # held by another resource where it was written: imported into one a person chooses
        main = pack['itemList'][0].get('data') or {}
        out.update({'isHeld': True, 'holderKindList': list(declared['holderKindList']), 'heldBy': pack.get('heldBy'), 'isKeyTaken': False,
                    'summary': {'type': main.get('type'), 'itemCount': len(main.get('itemList') or []), 'groupCount': len(main.get('groupList') or [])}})
    if tool:
        out['isTaken'] = tool_takes(pack['kind'], tool)
        out['takenWhy'] = '' if out['isTaken'] else (f'{TOOL_LABEL.get(tool, tool)} does not take a {declared["label"].lower()}: open it in '
                                                     + ', '.join(TOOL_LABEL.get(one, one) for one in declared['toolList']))
    return out


@api('file/export', 'a resource written as a file: to a path (the file there before kept beside it), or into the export folder for a browser to download')
def export(ctx, key: str, path: Optional[str] = None, container: Optional[str] = None, fileName: Optional[str] = None) -> dict:
    record = ctx.project.workspace.record(key)
    if not record:
        raise not_found(f'the workspace has no resource {key}')
    kind = record.get('kind') or ''
    declared = kind_declared(kind)
    pack = pack_build(ctx.project, key)
    chosen = container_check(container, path or fileName or '', kind)
    if path:
        target = os.path.realpath(os.path.expanduser(str(path)))
        if not os.path.splitext(target)[1]:
            target += extension_of(chosen)
        for other in registry_list(ctx.project):
            if os.path.realpath(other['path']) == target and other['key'] != key:
                raise conflict(f'{os.path.basename(target)} is open here as another resource: close it first, or export to another file')
        before = None
        if os.path.isfile(target):
            with open(target, 'rb') as stream:
                before = stream.read()
        data, kept = pack_bytes_build(pack, chosen, before)
        back = ''
        if before is not None:
            back = side_path(target, BACK_WORD)
            file_write_whole(back, before)
        file_write_whole(target, data)
        return {'path': target, 'fileName': os.path.basename(target), 'container': chosen, 'kind': kind, 'name': pack['name'], 'isKept': kept['isKept'],
                'why': kept['why'], 'isCommentLost': kept['isCommentLost'], **({'backPath': back} if back else {})}
    extension = extension_of(chosen)
    file_name = file_name_check(fileName, extension, 'the file name') or f'{_name_safe(pack["name"] or key)}{extension}'
    data, _kept = pack_bytes_build(pack, chosen)
    export_id = export_write(ctx.project, EXPORT_FOLDER, data, extension, {'fileName': file_name, 'kind': kind, 'key': key, 'container': chosen, 'label': declared['label']})
    return {'exportId': export_id, 'fileName': file_name, 'container': chosen, 'kind': kind, 'name': pack['name']}


def _name_safe(name: str) -> str:
    import re
    text = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', '-', str(name or '')).strip(' .-')
    return text[:120] or 'resource'


@api('file/download', 'a file the export of a resource wrote, to download: { fileName, mimeType, base64 }')
def download(ctx, exportId: str) -> dict:
    for container in ('yaml', 'zip'):
        extension = extension_of(container)
        if os.path.isfile(ctx.project.path(*EXPORT_FOLDER, f'{exportId}{extension}')):
            out = export_read(ctx.project, EXPORT_FOLDER, exportId, extension, f'resource{extension}', 'the file of that export is gone: export it again')
            return {**out, 'mimeType': MIME_BY_CONTAINER[container]}
    raise not_found('the file of that export is gone: export it again')


@api('file/import', 'a copy of the resource of a file in the workspace (a new id when its own is taken): in the data folder of what it names. A file of a held kind (a scope) is imported into the holder named (holder: a database or a plan), never under the key it had')
def import_file(ctx, path: Optional[str] = None, content: Optional[str] = None, name: Optional[str] = None, tool: Optional[str] = None, holder: Optional[str] = None,
                newName: Optional[str] = None) -> dict:
    pack, _container, file_name, _real = _pack_of(path, content, name)
    declared = FILE_KIND[pack['kind']]
    if tool and not tool_takes(pack['kind'], tool):
        raise invalid(f'{TOOL_LABEL.get(tool, tool)} does not take a {declared["label"].lower()}: import it in ' + ', '.join(TOOL_LABEL.get(one, one) for one in declared['toolList']))
    if declared.get('heldUnder'):
        if not holder:
            raise invalid(f'a {declared["label"].lower()} is imported into what holds it: name it (holder: a {", a ".join(FILE_KIND[one]["label"].lower() for one in declared["holderKindList"])})')
        return {**HELD_IMPORT[pack['kind']](ctx.project, str(holder), pack, file_name, newName or ''), 'fileName': file_name}
    return {**pack_import(ctx.project, pack), 'fileName': file_name}


@api('file/open', 'a file opened as External: its resource worked on where the file is, the file staying the truth (changes in {name}-temp until saved)')
def open_file(ctx, path: str, tool: Optional[str] = None) -> dict:
    return file_open(ctx.project, path, tool or '')


@api('file/list', 'the files opened as External here, each with whether it has changes not saved and whether it changed on the disk')
def list_file(ctx) -> dict:
    return {'fileList': file_list(ctx.project)}


@api('file/get', 'the file a resource opened as External lies in')
def get_file(ctx, key: str) -> dict:
    return file_state(ctx.project, key)


@api('file/save', 'the file of a resource opened as External written (the file before kept as {name}-back); path: Save As, the resource following that file')
def save_file(ctx, key: str, path: Optional[str] = None, container: Optional[str] = None, isOverwrite: bool = False) -> dict:
    return file_save(ctx.project, key, path=path, container=container, is_overwrite=bool(isOverwrite))


@api('file/discard', 'what is not saved of a file opened as External thrown away: its resource read again from the file')
def discard_file(ctx, key: str) -> dict:
    return file_discard(ctx.project, key)


@api('file/close', 'a file opened as External forgotten here; with changes not saved, refused unless isDiscarded')
def close_file(ctx, key: str, isDiscarded: bool = False) -> dict:
    return file_close(ctx.project, key, is_discarded=bool(isDiscarded))
