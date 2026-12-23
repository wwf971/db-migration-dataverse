"""Things written as YAML files of their own instead of a pack (doc/dmt_impl_pack.md#yaml-files-instead-of-a-pack):
what an export chose, each thing the very file an entry of a pack is (a resource of the tools: its resource
file, dmt.resource/1, every item inline; a resource of the input tool: its file of the fixed format; a thing of
a plugin: its file), written into a folder under a file name a person gives. **No zip is written, and no
pack.yaml**: a file is read again by what reads a resource file alone (a pack of one).

    yaml_file_name(name, fallback)      the name a file gets when none is given, from the name of its thing
    yaml_name_list(built_list)          the file name of each thing: the one given, checked, else one made of
                                        its name; no two alike
    yaml_refuse_lock(is_locked)         a lock is of a pack: refused, in words
    yaml_files_write(project, path, built_list, is_overwrite)
                                        the files written into the folder, every one or none: a file there
                                        already is never written over unless asked

Every tool writing packs writes these the same way (dmt/pack/pack_main.py, dmt/check_input/input_pack.py); the
Rust version of the app the same (rust-core/src/pack_yaml.rs).
"""
from __future__ import annotations

import os
import re
from typing import List, Optional

from dmt.core.error import conflict, invalid
from dmt.util.export_file import FILE_NAME_RESERVED, file_name_check

YAML_EXTENSION = '.yaml'
YAML_CONTAINER = 'yaml'
NAME_LENGTH_MAX = 100
# how many names a refusal says before it says how many more there are
NAME_SAID_MAX = 5


def _stem_of(text: str) -> str:
    """a text made the stem of a file name: what a name cannot hold made a dash, nothing left at its ends
    that a file name does not end with; '' when nothing is left, or the name is one Windows keeps"""
    stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', '-', str(text or '')).strip(' .-')[:NAME_LENGTH_MAX].rstrip(' .')
    return '' if stem.split('.')[0].strip().upper() in FILE_NAME_RESERVED else stem


def yaml_file_name(name: str, fallback: str = '') -> str:
    """the name a file gets when none is given: the name of its thing made safe as a file name, else the
    fallback ({kind}-{id}), ending .yaml"""
    return f'{_stem_of(name) or _stem_of(fallback) or "resource"}{YAML_EXTENSION}'


def yaml_name_list(built_list: List[dict]) -> List[str]:
    """The file name of each thing ([{ kind, id, name, fileName? }]), in their order. One given (fileName) is
    checked as every file name a person gives (dmt/util/export_file.py: .yaml added when it does not end with
    it) and kept as it is: two alike are refused, whatever their case (a folder of Windows holds one of them).
    One not given is made of the name of the thing, a number after it when another file has that name"""
    out: List[Optional[str]] = []
    taken = set()
    for one in built_list:
        said = one.get('fileName')
        if said is None or (isinstance(said, str) and not said.strip()):
            out.append(None)
            continue
        name = file_name_check(said, YAML_EXTENSION, f'the file name of {one["name"]}')
        if name.lower() in taken:
            raise invalid(f'two things would be written as {name}: give each file a name of its own')
        taken.add(name.lower())
        out.append(name)
    for index, one in enumerate(built_list):
        if out[index] is not None:
            continue
        first = yaml_file_name(one['name'], f'{one["kind"]}-{one["id"]}')
        stem = first[:-len(YAML_EXTENSION)]
        name, number = first, 1
        while name.lower() in taken:
            number += 1
            name = f'{stem} ({number}){YAML_EXTENSION}'
        taken.add(name.lower())
        out[index] = name
    return [str(one) for one in out]


def yaml_refuse_lock(is_locked: bool) -> None:
    if is_locked:
        raise invalid('YAML files are not locked: a lock is the hash of every file kept in a pack. Export a pack to lock it')


def _names_said(name_list: List[str]) -> str:
    said = ', '.join(name_list[:NAME_SAID_MAX])
    more = len(name_list) - NAME_SAID_MAX
    return f'{said} and {more} more' if more > 0 else said


def yaml_files_write(project, path: Optional[str], built_list: List[dict], is_overwrite: bool = False) -> dict:
    """The things built ([{ type, kind, id, name, fileName?, data (bytes) }]) written into the folder at path,
    each a file of its own: { path, fileList: [{ type, kind, id, name, fileName, path, size }],
    overwrittenList }. The folder is made when it is not there. Everything is checked before anything is
    written, so the folder gets every file or none:

        no folder named                       refused: a browser has none, and exports a pack
        a file open here as External          refused: it is written by its own Save
        a file of that name there already     refused with the names, nothing written; is_overwrite: written
                                              over (overwrittenList says which), nothing kept beside it: a
                                              folder of files is read whole by what takes it
    """
    from dmt.file.file_external import registry_list
    from dmt.file.file_pack import file_write_whole
    if not path or not str(path).strip():
        raise invalid('YAML files are written into a folder: say which (path). A browser has none: export a pack there')
    folder = os.path.realpath(os.path.expanduser(str(path)))
    if os.path.exists(folder) and not os.path.isdir(folder):
        raise invalid(f'{folder} is a file: YAML files are written into a folder')
    name_list = yaml_name_list(built_list)
    target_list = [os.path.join(folder, name) for name in name_list]
    open_set = {os.path.realpath(one['path']) for one in registry_list(project)}
    open_list = [name for name, target in zip(name_list, target_list) if os.path.realpath(target) in open_set]
    if open_list:
        raise conflict(f'{_names_said(open_list)} of {folder} {"is" if len(open_list) == 1 else "are"} open here: close {"it" if len(open_list) == 1 else "them"} first, or give other file names')
    folder_list = [name for name, target in zip(name_list, target_list) if os.path.isdir(target)]
    if folder_list:
        raise invalid(f'{_names_said(folder_list)} of {folder} {"is a folder" if len(folder_list) == 1 else "are folders"}: give other file names')
    existing_list = [name for name, target in zip(name_list, target_list) if os.path.lexists(target)]
    if existing_list and not is_overwrite:
        raise conflict(f'{folder} holds {_names_said(existing_list)} already: nothing was written. Give other file names, choose another folder, or say to write over them')
    os.makedirs(folder, exist_ok=True)
    file_list = []
    for one, name, target in zip(built_list, name_list, target_list):
        file_write_whole(target, one['data'])
        file_list.append({'type': one['type'], 'kind': one['kind'], 'id': one['id'], 'name': one['name'], 'fileName': name, 'path': target, 'size': len(one['data'])})
    return {'path': folder, 'fileList': file_list, 'overwrittenList': existing_list}
