"""Files the tool writes for a person to download (doc/dmt_impl_export_file.md): an Excel list, an HTML
diagram. Each export is a file of the export folder of the workspace, beside a sidecar holding the name
a person gave it, so a reply of Activity downloads it again after the app is opened again:

    {project}/export/{folder}/{exportId}{extension}     the file, written whole (by rename)
    {project}/export/{folder}/{exportId}.json           { fileName, ...what the export says of itself }

    file_name_check(name, extension, what)    the name a person chose, its extension added; None: none
    export_write(project, folder, data, extension, meta)  -> exportId
    export_read(project, folder, exportId, extension, name_default, missing)
                                              -> { fileName, mimeType, base64, meta }

The same rules of a name are checked by the app before anything runs (plugins/export-file.jsx).
"""
from __future__ import annotations

import base64
import json
import os
import re
from typing import Optional, Tuple, Union

from dmt.core.error import invalid, not_found
from dmt.util.fileio import yaml_read
from dmt.util.ids import id_new

FILE_NAME_MAX = 150
FILE_NAME_FORBIDDEN = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
FILE_NAME_RESERVED = {'CON', 'PRN', 'AUX', 'NUL', *(f'{port}{n}' for port in ('COM', 'LPT') for n in range(1, 10))}
MIME_BY_EXTENSION = {'.xlsx': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', '.html': 'text/html'}
EXPORT_ID = re.compile(r'[a-z0-9]+')


def file_name_check(name, extension: str = '.xlsx', what: str = 'the file name') -> Optional[str]:
    """the download name a person chose, with its extension; None keeps the default. what: how the
    name is said in the message refusing it"""
    if name is None:
        return None
    if not isinstance(name, str) or not name.strip():
        raise invalid(f'{what} must be nonempty text')
    name = name.strip()
    if not name.lower().endswith(extension):
        name += extension
    stem = name[:-len(extension)]
    if (FILE_NAME_FORBIDDEN.search(name) or not stem or stem.rstrip(' .') != stem
            or stem.split('.')[0].strip().upper() in FILE_NAME_RESERVED or len(name) > FILE_NAME_MAX):
        raise invalid(f'{what} cannot contain < > : " / \\ | ? * or control characters, end with a dot or space, '
                      f'be a reserved Windows name, or exceed {FILE_NAME_MAX} characters')
    return name


def export_id_check(export_id) -> str:
    if not isinstance(export_id, str) or not EXPORT_ID.fullmatch(export_id):
        raise invalid('Invalid export id')
    return export_id


def export_write(project, folder: Tuple[str, ...], data: Union[bytes, str], extension: str, meta: dict, export_id: Optional[str] = None) -> str:
    """the file of an export and its sidecar, in the export folder; the file is written whole: to a
    temporary file, flushed to the disk, then renamed, so a file of the folder is always complete"""
    from dmt.util.fileio import text_write_atomic
    export_id = export_id or id_new()
    path_folder = project.path(*folder)
    os.makedirs(path_folder, exist_ok=True)
    text_write_atomic(os.path.join(path_folder, export_id + '.json'), json.dumps(meta, ensure_ascii=False, indent=1))
    path = os.path.join(path_folder, export_id + extension)
    temporary = path + '.tmp'
    try:
        with open(temporary, 'xb') as stream:
            stream.write(data.encode('utf-8') if isinstance(data, str) else data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.remove(temporary)
    return export_id


def export_read(project, folder: Tuple[str, ...], export_id, extension: str, name_default: str, missing: str) -> dict:
    """a file exported before, to download: its name (the sidecar's, else name_default), its type, its
    bytes as base64, and what its sidecar says (meta). missing: the message when it is gone"""
    path = project.path(*folder, export_id_check(export_id) + extension)
    if not os.path.isfile(path):
        raise not_found(missing)
    with open(path, 'rb') as stream:
        data = base64.b64encode(stream.read()).decode('ascii')
    # an export from before file names could be chosen has no sidecar
    meta = yaml_read(project.path(*folder, export_id + '.json'), {}) or {}
    return {'fileName': meta.get('fileName') or name_default, 'base64': data, 'mimeType': MIME_BY_EXTENSION.get(extension, 'application/octet-stream'), 'meta': meta}
