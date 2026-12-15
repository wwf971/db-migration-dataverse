"""A pack: one resource as a file (doc/dmt_impl_file.md#the-pack).

    format     dmt.resource/1
    kind       the kind of its main item (FILE_KIND of file_kind.py)
    name       its name; key: the key it had where it was written (its id)
    toolList   the tools taking it
    written    { time, by, version, folder }: when and from what it was written (said, never followed)
    needList   what it names outside itself, by key, with what it was then: [{ key, kind, name }]. A
               workspace it is opened in finds them by key or not: not found is an abnormality of the
               resource (another instance bound, another name pointed at), never an error of the file
    base       of a temp file only: { hash } of the file its changes were made on
    itemList   its items, the main one first: [{ part, kind, name, lang, pathList, data }]; part ''
               is the main item, else the suffix of its key under the main key ('.scope.ab')
    heldBy     of a held kind (a scope: heldUnder of file_kind.py): { kind, key, name } of what held it
               where it was written (said, never followed: it is imported into a holder a person chooses)
    fileList   of a kind whose run folder goes with it (isRunFile: a check report holding the execution
               as it was): [{ path, size }], the files of run/{folder}/{key}/ by their path there. Only a
               zip carries them (run/{path}); placed, they are its run folder again

**Two containers of one layout** (CONTAINER_LIST):

    yaml   one file, every item inline (data): what a small resource is written as
    zip    a folder of files: resource.yaml (the manifest above, each item saying its file instead of
           its data) and item/{part}.yaml (a reading: item/{part}.json, as the tool keeps it), so a
           database with thousands of tables is a zip a person can still open and read

A file holding a main item alone, of a format a kind declares (bareFormat: a check report a version
before wrote as JSON or YAML), is read as a pack of that kind (pack_of_bare).

A YAML text is written with yaml_text_write (dmt/util/yaml_text.py): over the text the file had, only
what changed is rewritten, so what a person wrote around the values (comments, order, quoting) stays.

Start reading at pack_build; pack_read and pack_write are the file, pack_hash what is compared.
"""
from __future__ import annotations

import base64
import binascii
import io
import json
import os
import re
import zipfile
from typing import Any, Dict, List, Optional, Tuple

import yaml

from dmt.core.error import invalid, not_found
from dmt.file.file_kind import CONTAINER_LIST, EXTENSION_BY_CONTAINER, FILE_KIND, RUN_FILE_FOLDER, draft_of, held_key_split, kind_declared, kind_of_bare, part_of, path_of, secret_cut
from dmt.util.fileio import hash_data, yaml_read
from dmt.util.ids import id_new, time_now
from dmt.util.yaml_text import yaml_text_read, yaml_text_write

PACK_FORMAT = 'dmt.resource/1'
MANIFEST_FILE = 'resource.yaml'
ITEM_FOLDER = 'item'
# what was read from a database, kept as the tool wrote it inside a zip: large, read by machines
READING_KIND_SET = {'table-list', 'choice-list', 'canvas'}
HEADER = ('# A resource of db-migration-tool (doc/dmt_impl_file.md), an entry of a pack (doc/dmt_impl_pack.md): open the pack\n'
          '# in the app (drop it on the window), or import it: dmt file open | dmt pack import <pack>. What it names outside itself is under needList.\n')
# of a held kind (a scope): imported into what will hold it, never opened where it is
HEADER_HELD = ('# A {label} of db-migration-tool (doc/dmt_impl_file.md): import it into a database or a plan (drop it on the\n'
               '# window, or Import a scope…), or: dmt pack import <pack> --holder <id>. What held it is said under heldBy.\n')
ZIP_MAGIC = b'PK\x03\x04'
# what of a run folder never goes into a file: who runs it now, a request to it, and the keys of the
# target a run reads again (what a run needs, not what it found)
RUN_FILE_SKIP = {'run.lock', 'control.json'}
RUN_FILE_SKIP_FOLDER = {'key'}
# a path of a file carried in a pack: words of letters, digits, '.', '_', '-' joined by '/', none '..'
FILE_PATH_REGEX = re.compile(r'^(?!.*(^|/)\.\.?(/|$))[A-Za-z0-9_.-]+(/[A-Za-z0-9_.-]+)*$')


def container_of(path: str, data: Optional[bytes] = None) -> str:
    """the container of a file: what its bytes say (a zip starts with PK), else its extension"""
    if data is not None:
        return 'zip' if data[:4] == ZIP_MAGIC else 'yaml'
    return 'zip' if str(path or '').lower().endswith('.zip') else 'yaml'


def container_check(container: Optional[str], path: str = '', kind: str = '') -> str:
    """the container asked for, else what the path says by its extension, else the kind's own"""
    if container:
        if container not in CONTAINER_LIST:
            raise invalid(f'a file is one of {", ".join(CONTAINER_LIST)}, not {container}')
        return container
    lower = str(path or '').lower()
    if lower.endswith('.zip'):
        return 'zip'
    if lower.endswith('.yaml') or lower.endswith('.yml'):
        return 'yaml'
    return (FILE_KIND.get(kind) or {}).get('container') or 'yaml'


def _item_lang(workspace, key: str) -> str:
    folder = workspace.item_dir(key)
    return str(((yaml_read(os.path.join(folder, 'item.yaml'), {}) or {}) if folder else {}).get('lang') or 'yaml')


def _need_list(project, main_key: str, item_list: List[dict]) -> List[dict]:
    """what the items name outside the resource, by key (dmt/core/isolation.py REFERENCE_BY_KIND), with
    what each is here now"""
    from dmt.core.isolation import references_of
    seen, out = set(), []
    for item in item_list:
        try:
            ref_list = references_of(item['kind'], item['data'])
        except Exception:
            ref_list = []
        for ref_kind, value in ref_list:
            if ref_kind != 'key' or value == main_key or value.startswith(main_key + '.'):
                continue
            # an item held under another resource (the reading {db}.canvas.{c} a plan copied a table from) is named by
            # that resource: what a person binds anew is a database, never one of its readings
            value = value.split('.', 1)[0]
            if value == main_key or value in seen:
                continue
            seen.add(value)
            record = project.workspace.record(value)
            out.append({'key': value, 'kind': (record or {}).get('kind') or '', 'name': (record or {}).get('name') or ''})
    return out


def run_file_list(folder: str) -> List[dict]:
    """the files of a run folder that go into a file: [{ path, size, source }] by their path in it
    (posix), the lock, a request and the keys of the target left out"""
    out: List[dict] = []
    if not folder or not os.path.isdir(folder):
        return out
    for base, dir_list, name_list in os.walk(folder):
        relative = os.path.relpath(base, folder)
        if relative == '.':
            dir_list[:] = [one for one in dir_list if one not in RUN_FILE_SKIP_FOLDER]
        dir_list.sort()
        for name in sorted(name_list):
            if relative == '.' and name in RUN_FILE_SKIP or name.endswith('.tmp'):
                continue
            source = os.path.join(base, name)
            path = name if relative == '.' else f'{relative.replace(os.sep, "/")}/{name}'
            if FILE_PATH_REGEX.match(path):
                out.append({'path': path, 'size': os.path.getsize(source), 'source': source})
    return out


def pack_envelope(kind: str, name: str, key: str, item_list: List[dict], folder: str = 'real', need_list: Optional[List[dict]] = None,
                  file_list: Optional[List[dict]] = None, held_by: Optional[dict] = None, secret: Optional[dict] = None) -> dict:
    """a pack of items made here: what it is, when and from what it was written. secret: the secrets of a
    connection carried beside its items (doc/dmt_impl_pack.md#the-secrets-of-a-connection): no item, and no part
    of what the pack holds (pack_hash)"""
    from dmt import __version__ as version
    out = {'format': PACK_FORMAT, 'kind': kind, 'name': name or key, 'key': key, 'toolList': list(kind_declared(kind)['toolList']),
           'written': {'time': time_now(), 'by': 'db-migration-tool', 'version': version, 'folder': folder or 'real'},
           **({'heldBy': held_by} if held_by else {}), 'needList': list(need_list or []), 'itemList': item_list}
    if file_list:
        out['fileList'] = file_list
    if secret:
        out['secret'] = secret
    return out


def held_by_of(project, kind: str, key: str) -> Optional[dict]:
    """{ kind, key, name } of what holds a resource of a held kind (a scope: its database or plan); None for another kind"""
    if not kind_declared(kind).get('heldUnder'):
        return None
    holder_key, _own = held_key_split(kind, key)
    record = project.workspace.record(holder_key) or {}
    return {'kind': record.get('kind') or '', 'key': holder_key, 'name': record.get('name') or (project.workspace.data(holder_key) or {}).get('name') or holder_key}


def pack_build(project, key: str, is_temp: bool = False, include_secret: bool = False) -> dict:
    """the pack of a resource of the workspace, its items at their heads. What is saved (is_temp False):
    its main item as a person works on it, a draft's document folded in (a check plan's changes not
    saved). The temp file of a file opened as External (is_temp True): the main item at its head and
    the draft as it is, so the changes stay changes"""
    workspace = project.workspace
    record = workspace.record(key)
    if not record:
        raise not_found(f'the workspace has no resource {key}')
    kind = record.get('kind') or ''
    declared = kind_declared(kind)
    draft = draft_of(kind)
    main = workspace.data_copy(key)
    draft_data = workspace.data_copy(key + draft) if draft and workspace.has(key + draft) else None
    draft_document = (draft_data or {}).get('document') if isinstance(draft_data, dict) else None
    if not is_temp and isinstance(draft_document, dict):
        main = draft_document
    item_list = [{'part': '', 'kind': kind, 'name': record.get('name') or '', 'lang': _item_lang(workspace, key), 'pathList': list(record.get('pathList') or []),
                  'data': secret_cut(kind, main)}]
    for one in sorted(workspace.records(), key=lambda each: each['key']):
        part = part_of(kind, key, one['key'], is_draft_taken=is_temp)
        if not part:
            continue
        data = workspace.data_copy(one['key'])
        if part == draft and not isinstance((data or {}).get('document'), dict):
            # a draft holding nothing is no change
            continue
        item_list.append({'part': part, 'kind': one.get('kind') or '', 'name': one.get('name') or '', 'lang': _item_lang(workspace, one['key']),
                          'pathList': list(one.get('pathList') or []), 'data': secret_cut(one.get('kind') or '', data)})
    folder = record.get('partition') or 'real'
    file_list = run_file_list(project.run_dir(folder, key)) if declared.get('isRunFile') else None
    secret = None
    if include_secret and kind == 'connection':
        # a pack a person exports with the secrets of its connections: what secret/{id}.yaml holds of this one
        from dmt.core.resource import ConnectionStore
        secret = ConnectionStore(project).secret_read(key)
    return pack_envelope(kind, record.get('name') or (main or {}).get('name') or key, key, item_list, folder, _need_list(project, key, item_list), file_list, held_by_of(project, kind, key), secret)


def pack_hash(pack: dict) -> str:
    """what a pack holds, whenever and from wherever it was written: two packs of one hash are the same
    resource as it was"""
    return hash_data({'kind': pack.get('kind'), 'itemList': [{key: one.get(key) for key in ('part', 'kind', 'name', 'data')} for one in pack.get('itemList') or []]})


def pack_of_bare(value: dict, kind: str) -> dict:
    """a file holding a main item alone (of the format its kind declares) as a pack of that kind: its key
    a new id, its name what it says of itself"""
    declared = kind_declared(kind)
    key = id_new()
    name = str(value.get('name') or (value.get('exec') or {}).get('name') or declared['label'])
    return {'format': PACK_FORMAT, 'kind': kind, 'name': name, 'key': key, 'toolList': list(declared['toolList']), 'written': {'format': value.get('format')},
            'needList': [], 'itemList': [{'part': '', 'kind': kind, 'name': name, 'lang': declared.get('lang') or 'yaml', 'pathList': [path_of(kind, key)], 'data': value}]}


def pack_check(value: Any, what: str = 'the file') -> dict:
    """a pack read from a file, checked: refused (invalid) when it is no resource file of the tool"""
    bare = kind_of_bare(value)
    if bare:
        value = pack_of_bare(value, bare)
    if not isinstance(value, dict) or value.get('format') != PACK_FORMAT:
        said = value.get('format') if isinstance(value, dict) else None
        raise invalid(f'{what} is no resource file of db-migration-tool (format {PACK_FORMAT})' + (f': it says format {said}' if said else ''))
    kind = str(value.get('kind') or '')
    kind_declared(kind)
    item_list = value.get('itemList')
    if not isinstance(item_list, list) or not item_list or not isinstance(item_list[0], dict) or item_list[0].get('part') not in ('', None):
        raise invalid(f'{what} holds no main item (itemList, its first item of part "")')
    part_seen = set()
    for one in item_list:
        if not isinstance(one, dict) or not isinstance(one.get('kind'), str) or not one.get('kind'):
            raise invalid(f'{what}: every item says its kind')
        part = str(one.get('part') or '')
        if part in part_seen:
            raise invalid(f'{what}: the part {part or "(main)"} is there twice')
        part_seen.add(part)
        if part and not re.match(r'^\.[A-Za-z0-9_.-]+$', part):
            raise invalid(f'{what}: {part} is no part of a key')
        one['part'] = part
    if not str(value.get('key') or '').strip():
        raise invalid(f'{what} says no key of its resource')
    value['needList'] = [one for one in value.get('needList') or [] if isinstance(one, dict) and one.get('key')]
    if not isinstance(value.get('heldBy'), dict):
        value.pop('heldBy', None)
    file_list = value.get('fileList') or []
    if file_list and not (FILE_KIND.get(kind) or {}).get('isRunFile'):
        raise invalid(f'{what}: a {kind_declared(kind)["label"].lower()} carries no files')
    for one in file_list:
        # a path climbing out of the folder it is placed in, or naming the disk, is never followed
        if not isinstance(one, dict) or not FILE_PATH_REGEX.match(str(one.get('path') or '')):
            raise invalid(f'{what}: {(one or {}).get("path") if isinstance(one, dict) else one} is no path of a file it may carry')
    if file_list:
        value['fileList'] = [{'path': str(one['path']), 'size': int(one.get('size') or 0), **({'source': one['source']} if one.get('source') else {})} for one in file_list]
    return value


# ---------- the containers

def _part_file(part: str, kind: str) -> str:
    """where an item lies in a zip: item/{kind}.yaml the main one, item/scope/ab.yaml a part, a reading as json"""
    stem = part.lstrip('.').replace('.', '/') if part else kind
    return f'{ITEM_FOLDER}/{stem}' + ('.json' if kind in READING_KIND_SET else '.yaml')


def _manifest_of(pack: dict) -> dict:
    """what the manifest of a zip says: the pack but its items (and what it holds only in memory)"""
    out = {key: value for key, value in pack.items() if key != 'itemList' and not key.startswith('_')}
    if pack.get('fileList'):
        out['fileList'] = [{'path': one['path'], 'size': one.get('size') or 0} for one in pack['fileList']]
    return out


def _file_entry(path: str) -> str:
    return f'{RUN_FILE_FOLDER}/{path}'


def pack_file_bytes(pack: dict, one: dict) -> bytes:
    """the bytes of a file a pack carries: from where it lies (a pack built here), else from the zip it was read from"""
    if one.get('source'):
        with open(one['source'], 'rb') as stream:
            return stream.read()
    data = pack.get('_zip')
    if data is None:
        raise invalid(f'the file {one["path"]} of the pack is nowhere to read')
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        return archive.read(_file_entry(one['path']))


def pack_file_place(pack: dict, folder: str) -> int:
    """the files a pack carries written into a folder (its run folder), each where its path says and
    never outside it: how many"""
    count = 0
    root = os.path.realpath(folder)
    for one in pack.get('fileList') or []:
        target = os.path.realpath(os.path.join(root, *one['path'].split('/')))
        if not target.startswith(root + os.sep):
            raise invalid(f'{one["path"]} lies outside the folder a file is placed in')
        file_write_whole(target, pack_file_bytes(pack, one))
        count += 1
    return count


def pack_text_build(pack: dict, text_before: Optional[str] = None) -> dict:
    """the text of the yaml container: { text, isKept, why }"""
    if text_before is None:
        written = yaml_text_write(pack, None)
        declared = FILE_KIND.get(str(pack.get('kind') or '')) or {}
        header = HEADER_HELD.format(label=declared['label'].lower()) if declared.get('heldUnder') else HEADER
        return {**written, 'text': header + written['text']}
    return yaml_text_write(pack, text_before)


def pack_bytes_build(pack: dict, container: str, before: Optional[bytes] = None) -> Tuple[bytes, dict]:
    """the bytes of a file holding a pack, in a container, over what the file held before (its
    comments kept): (bytes, { isKept, why, isTextBefore, isCommentLost }): isCommentLost when there
    was a text before and what a person wrote around its values could not be kept (why)"""
    if container == 'yaml':
        if pack.get('fileList'):
            raise invalid(f'{pack.get("name") or "the resource"} carries {len(pack["fileList"])} files of its run (every row\'s outcome): '
                          'a YAML file holds none, so it is written as a zip')
        text_before = before.decode('utf-8') if before and container_of('', before) == 'yaml' else None
        written = pack_text_build(pack, text_before)
        return written['text'].encode('utf-8'), {'isKept': written['isKept'], 'why': written['why'], 'isTextBefore': text_before is not None,
                                                 'isCommentLost': text_before is not None and not written['isKept']}
    entry_before: Dict[str, str] = {}
    if before and container_of('', before) == 'zip':
        try:
            with zipfile.ZipFile(io.BytesIO(before)) as archive:
                for name in archive.namelist():
                    if name.endswith('.yaml'):
                        entry_before[name] = archive.read(name).decode('utf-8')
        except zipfile.BadZipFile:
            entry_before = {}
    manifest = _manifest_of(pack)
    manifest['itemList'] = []
    kept_list: List[str] = []
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        entry_list = []
        for one in pack['itemList']:
            name = _part_file(one['part'], one['kind'])
            manifest['itemList'].append({**{key: value for key, value in one.items() if key != 'data'}, 'file': name})
            if name.endswith('.json'):
                entry_list.append((name, json.dumps(one.get('data'), ensure_ascii=False, indent=1) + '\n'))
            else:
                written = yaml_text_write(one.get('data'), entry_before.get(name))
                if not written['isKept'] and name in entry_before:
                    kept_list.append(written['why'])
                entry_list.append((name, written['text']))
        head = pack_text_build(manifest, entry_before.get(MANIFEST_FILE))
        if not head['isKept'] and MANIFEST_FILE in entry_before:
            kept_list.append(head['why'])
        archive.writestr(MANIFEST_FILE, head['text'])
        for name, text in entry_list:
            archive.writestr(name, text)
        for one in pack.get('fileList') or []:
            if one.get('source'):
                archive.write(one['source'], _file_entry(one['path']))
            else:
                archive.writestr(_file_entry(one['path']), pack_file_bytes(pack, one))
    is_kept = bool(entry_before) and not kept_list
    return buffer.getvalue(), {'isKept': is_kept, 'why': kept_list[0] if kept_list else ('' if entry_before else 'no file before: written as the tool writes it'),
                               'isTextBefore': bool(entry_before), 'isCommentLost': bool(kept_list)}


def pack_from_bytes(data: bytes, what: str = 'the file') -> Tuple[dict, str]:
    """(the pack a file holds, its container), checked"""
    container = container_of('', data)
    if container == 'yaml':
        try:
            text = data.decode('utf-8-sig')
            # a JSON text (a report a version before wrote) read as JSON: YAML does not take every one of them
            value = _json_or_none(text) if text.lstrip().startswith('{') else None
            value = yaml_text_read(text) if value is None else value
        except (UnicodeDecodeError, yaml.YAMLError) as error:
            raise invalid(f'{what} does not read as YAML: {error}')
        if isinstance(value, dict) and value.get('fileList'):
            raise invalid(f'{what} says it carries files: only a zip does')
        return pack_check(value, what), container
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            name_set = set(archive.namelist())
            if MANIFEST_FILE not in name_set:
                raise invalid(f'{what} is a zip without {MANIFEST_FILE}: no resource file of db-migration-tool')
            manifest = yaml_text_read(archive.read(MANIFEST_FILE).decode('utf-8'))
            if not isinstance(manifest, dict):
                raise invalid(f'{what}: {MANIFEST_FILE} holds no manifest')
            item_list = []
            for one in manifest.get('itemList') or []:
                if not isinstance(one, dict):
                    continue
                name = str(one.get('file') or '')
                if name not in name_set:
                    raise invalid(f'{what}: the item {one.get("part") or "(main)"} names {name or "no file"}, which the zip lacks')
                text = archive.read(name).decode('utf-8')
                data_one = json.loads(text) if name.endswith('.json') else yaml_text_read(text)
                item_list.append({**{key: value for key, value in one.items() if key != 'file'}, 'data': data_one})
            manifest['itemList'] = item_list
            for one in manifest.get('fileList') or []:
                if isinstance(one, dict) and FILE_PATH_REGEX.match(str(one.get('path') or '')) and _file_entry(one['path']) not in name_set:
                    raise invalid(f'{what}: it says it carries {one["path"]}, which the zip lacks')
    except zipfile.BadZipFile as error:
        raise invalid(f'{what} is no readable zip: {error}')
    except (UnicodeDecodeError, ValueError, yaml.YAMLError) as error:
        raise invalid(f'{what}: an entry of the zip does not read: {error}')
    pack = pack_check(manifest, what)
    if pack.get('fileList'):
        # its files are read from the zip when they are placed, never all at once
        pack['_zip'] = data
    return pack, container


def _json_or_none(text: str):
    try:
        return json.loads(text)
    except ValueError:
        return None


def pack_read(path: str) -> Tuple[dict, str, bytes]:
    """(pack, container, bytes) of a file on the disk"""
    if not os.path.isfile(path):
        raise not_found(f'there is no file {path}')
    with open(path, 'rb') as stream:
        data = stream.read()
    pack, container = pack_from_bytes(data, f'the file {os.path.basename(path)}')
    return pack, container, data


def pack_of_source(path: Optional[str], content: Optional[str], name: Optional[str]) -> Tuple[dict, str, str, str]:
    """(pack, container, file name, real path) of a file named by its path, or given as its bytes
    (base64: a browser has no path); real path '' for bytes"""
    if path:
        real = os.path.realpath(os.path.expanduser(str(path)))
        pack, container, _data = pack_read(real)
        return pack, container, os.path.basename(real), real
    if content is None:
        raise invalid('a file is named by its path, or given as its content (base64)')
    try:
        data = base64.b64decode(str(content), validate=True)
    except (binascii.Error, ValueError):
        raise invalid('the content of a file is given as base64')
    pack, container = pack_from_bytes(data, f'the file {name or ""}'.strip())
    return pack, container, str(name or ''), ''


def file_write_whole(path: str, data: bytes) -> None:
    """a file written whole: to a file beside it, flushed, renamed over it"""
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    temporary = path + '.tmp'
    try:
        with open(temporary, 'wb') as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.remove(temporary)


def extension_of(container: str) -> str:
    return EXTENSION_BY_CONTAINER[container]


# ---------- another key

def _token_regex(token: str):
    return re.compile(r'(?<![A-Za-z0-9])' + re.escape(token) + r'(?![A-Za-z0-9])')


def value_rekey(value: Any, before: str, after: str) -> Any:
    """a value with every place naming a key written with another: a string equal to it, a key under it
    (before.scope.x), a path through it (/database/before/canvas/x); mapping keys too. Keys are ids
    (base36 times): a token of them found inside other words is no key"""
    if before == after:
        return value
    regex = _token_regex(before)

    def walk(one):
        if isinstance(one, str):
            return regex.sub(after, one) if before in one else one
        if isinstance(one, dict):
            return {walk(key) if isinstance(key, str) else key: walk(each) for key, each in one.items()}
        if isinstance(one, list):
            return [walk(each) for each in one]
        return one
    return walk(value)


def pack_rekey(pack: dict, after: str) -> dict:
    """the pack of the resource under another key: its items, their paths and what they say of it"""
    before = str(pack['key'])
    if before == after:
        return pack
    out = dict(pack)
    out['itemList'] = [{**one, 'pathList': value_rekey(one.get('pathList') or [], before, after), 'data': value_rekey(one.get('data'), before, after)}
                       for one in pack['itemList']]
    out['key'] = after
    out['keyBefore'] = before
    return out
