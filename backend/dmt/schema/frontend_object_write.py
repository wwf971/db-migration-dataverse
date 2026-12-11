"""A frontend object the tool owns, written in the files of react-doc's asset layer
(doc/dmt_impl_doc_page.md#objects-the-tool-writes-itself; react-doc main/doc_page_impl_obj_frontend.md).

The migration schema is edited by people in the doc page, so the tool writes it through react-doc,
which refuses a write made on a head that changed meanwhile. The object of a database is different:
nobody edits it in the doc page, it holds what the tool read from the database, and the tool must
work on a machine with no react-doc. So the tool writes these files itself, exactly as the asset
layer keeps them (the storage type file-tree), and react-doc reads them like any object when the
doc page is served:

    {docPage}/.doc-page/object-frontend/{id}--{name}/
      object.yaml                         id, entry
      item/{entryId}/                     the entry: name, type, description, metadata
      item/{partition}/item-list.yaml     the records of the assets below: key, kind, itemId, name, pathList
      item/{partition}/{group}/{itemId}/  an asset item: item.yaml, {versionId}.{fileExt}

An asset is never changed in place: a write is a new version, which becomes the head; the versions
before it stay. Only the entry, which is the layer's own record of the object, is rewritten.
"""
from __future__ import annotations

import os
import re
import shutil
import threading
from typing import List, Optional

from dmt.core.error import conflict, invalid, not_found
from dmt.schema.frontend_object import ITEM_FOLDER, LIST_FILE, FrontendObject, object_folder_root
from dmt.util.fileio import bytes_write_atomic, dir_make, text_write_atomic, yaml_dump, yaml_read, yaml_write_atomic
from dmt.util.ids import id_new, time_stamp

OBJECT_HEADER = ('A frontend object written by db-migration-tool: everything of it is in this folder (design: react-doc\n'
                 'main/doc_page_impl_obj_frontend.md#the-folder-of-an-object).')
LIST_HEADER = ('the assets of the frontend object lying in this folder and below, down to a folder with an\n'
               'item-list.yaml of its own (doc_page_impl_obj_frontend.md#the-item-lists)')
LANG_INFO = {'yaml': ('text/yaml', 'yaml'), 'json': ('application/json', 'json'), 'md': ('text/markdown', 'md'), 'sql': ('application/sql', 'sql'),
             'latex': ('application/x-latex', 'tex')}
# any other language a text is written in (the data of a component a card of a diagram holds: python,
# a word of its own): a plain text with the language as its extension, as react-doc's asset layer keeps it
LANG_TEXT_REGEX = re.compile(r'^[a-z][a-z0-9+_-]{0,31}$')


def lang_info_of(lang: str):
    """(content type, file extension) of an item written in a language; invalid for what is no language"""
    if lang in LANG_INFO:
        return LANG_INFO[lang]
    if LANG_TEXT_REGEX.match(str(lang or '')):
        return ('text/plain', lang)
    raise invalid(f'an item is written in a language: one of {sorted(LANG_INFO)}, or a word of letters, digits, "+", "_" and "-"')
KEY_REGEX = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.-]*$')
EVENT_KEEP = 40

# one writer at a time in a process: an item list is read, changed and written
_lock = threading.RLock()


# what a write asks first (dmt/core/app_instance.py): set by the backend serving a window, which may write
# only while it holds the lease of its data folder; None elsewhere (the command line, a run)
WRITE_GUARD = None


# how many writes this process began: whoever keeps an object read (WorkspaceObject) looks again
# when it moved, without scanning the folders of the object at every use
_write_count = 0


def write_count() -> int:
    return _write_count


def write_guard() -> None:
    global _write_count
    _write_count += 1
    if WRITE_GUARD is not None:
        WRITE_GUARD()


def _hash_of(text: str) -> str:
    return _hash_of_bytes(text.encode('utf-8'))


def _hash_of_bytes(data: bytes) -> str:
    """the hash of a version's bytes, as react-doc's asset layer makes it (sha1 of the bytes)"""
    import hashlib
    return hashlib.sha1(data).hexdigest()


FILE_EXT_REGEX = re.compile(r'^[0-9a-z]{1,12}$')
CONTENT_TYPE_REGEX = re.compile(r'^[A-Za-z0-9.+-]+/[A-Za-z0-9.+-]+$')


def folder_name_of(object_id: str, name: str, type_id: str) -> str:
    """{id}--{name} in ASCII; a name with no ASCII gives way to the type"""
    ascii_name = re.sub(r'[^A-Za-z0-9 ._-]+', '', str(name or '')).strip(' .')
    return f'{object_id}--{ascii_name[:48] or type_id}'


def _version_of(version_id: str, text: str, note: str, prev: Optional[str], data: Optional[bytes] = None,
                dependency_list: Optional[List[dict]] = None) -> dict:
    """a version of text, or of bytes (data: a file); dependency_list: what its data depends on
    (react-doc main/doc_page_impl_asset.md#dependencies: [{ type: asset, itemId }])"""
    raw = data if data is not None else text.encode('utf-8')
    return {'versionId': version_id, 'versionIdPrevList': [prev] if prev else [], 'time': time_stamp(), 'note': note or '',
            'size': len(raw), 'hash': _hash_of_bytes(raw), 'isLocked': False, 'dependencyList': list(dependency_list or [])}


MANAGER_REF_REGEX = re.compile(r'^asset:[A-Za-z0-9_-]+/[0-9a-z]+$')


def manager_normalize(manager: Optional[dict]) -> Optional[dict]:
    """the item fully managing another, as react-doc's asset layer writes it (main/doc_page_impl_asset.md#managed-items):
    { ref: asset:{store}/{itemId}, role? }; None for none"""
    if manager is None:
        return None
    ref = str((manager or {}).get('ref') or '').strip()
    if not MANAGER_REF_REGEX.match(ref):
        raise invalid('manager.ref names the managing item: asset:{store}/{itemId}')
    role = str((manager or {}).get('role') or '').strip()
    return {'ref': ref, 'role': role} if role else {'ref': ref}


def _item_create(item_dir: str, item_id: str, text: str, lang: str, owner: dict, note: str, manager: Optional[dict] = None,
                 data: Optional[bytes] = None, content_type: str = '', file_ext: str = '', dependency_list: Optional[List[dict]] = None) -> dict:
    """an item with its first version: text in a language, or bytes (data: a file, with its content type and
    extension, in no language)"""
    if data is None:
        content_type, ext = lang_info_of(lang)
    else:
        ext = str(file_ext or 'bin').lower()
        if not FILE_EXT_REGEX.match(ext):
            raise invalid(f'the extension of a file is letters and digits: {file_ext!r}')
        content_type = str(content_type or 'application/octet-stream')
        if not CONTENT_TYPE_REGEX.match(content_type):
            raise invalid(f'the content type of a file is a type and a subtype: {content_type!r}')
        lang = ''
    version_id = id_new()
    version = _version_of(version_id, text, note, None, data, dependency_list)
    meta = {'itemId': item_id, 'name': '', 'lang': lang, 'contentType': content_type, 'fileExt': ext, 'owner': owner,
            'versionIdHead': version_id, 'isDeleted': False, 'isLocked': False, 'timeCreated': version['time'],
            'versionList': [version], 'eventList': [{'eventType': 'create', 'time': version['time'], 'versionId': version_id}]}
    manager = manager_normalize(manager)
    if manager:
        if manager['ref'].endswith(f'/{item_id}'):
            raise invalid('an item does not manage itself')
        meta['manager'] = manager
    if data is None:
        text_write_atomic(os.path.join(item_dir, f'{version_id}.{ext}'), text)
    else:
        bytes_write_atomic(os.path.join(item_dir, f'{version_id}.{ext}'), data)
    yaml_write_atomic(os.path.join(item_dir, 'item.yaml'), meta)
    return meta


def _item_meta(item_dir: str) -> dict:
    meta = yaml_read(os.path.join(item_dir, 'item.yaml'), None)
    if not isinstance(meta, dict):
        raise not_found(f'no item at {item_dir}')
    return meta


def _event_add(meta: dict, event: dict) -> None:
    meta['eventList'] = [*(meta.get('eventList') or []), event][-EVENT_KEEP:]


def _item_version_add(item_dir: str, text: str, note: str, dependency_list: Optional[List[dict]] = None) -> dict:
    """a new version of an item, which becomes its head; unchanged text writes nothing. dependency_list: what
    the new data depends on (None: those of the head kept)"""
    meta = _item_meta(item_dir)
    head = meta.get('versionIdHead')
    current = next((one for one in meta.get('versionList') or [] if one.get('versionId') == head), None)
    if current and current.get('hash') == _hash_of(text):
        return current
    version_id = id_new()
    version = _version_of(version_id, text, note, head, None, dependency_list if dependency_list is not None else (current or {}).get('dependencyList'))
    text_write_atomic(os.path.join(item_dir, f'{version_id}.{meta.get("fileExt") or "yaml"}'), text)
    meta['versionList'] = [*(meta.get('versionList') or []), version]
    meta['versionIdHead'] = version_id
    _event_add(meta, {'eventType': 'update', 'time': version['time'], 'versionId': version_id})
    yaml_write_atomic(os.path.join(item_dir, 'item.yaml'), meta)
    return version


def _item_head_set(item_dir: str, version_id: str) -> dict:
    """the head moves to an existing version (the asset layer's checkout); a later version branches from it"""
    meta = _item_meta(item_dir)
    if meta.get('isLocked'):
        raise invalid('the item is locked')
    if not any(one.get('versionId') == version_id for one in meta.get('versionList') or []):
        raise not_found(f'the item has no version {version_id}')
    meta['versionIdHead'] = version_id
    _event_add(meta, {'eventType': 'checkout', 'time': time_stamp(), 'versionId': version_id})
    yaml_write_atomic(os.path.join(item_dir, 'item.yaml'), meta)
    return meta


def _item_version_remove(item_dir: str, version_id: str) -> dict:
    """a version removed with its file, as the asset layer removes one: never the head, never the only
    one, never a locked one; the versions made from it name what it was made from, so the ancestry of
    every version left is kept"""
    meta = _item_meta(item_dir)
    if meta.get('isLocked'):
        raise invalid('the item is locked')
    version = next((one for one in meta.get('versionList') or [] if one.get('versionId') == version_id), None)
    if not version:
        raise not_found(f'the item has no version {version_id}')
    if version.get('isLocked'):
        raise invalid('the version is locked')
    if meta.get('versionIdHead') == version_id:
        raise invalid('the head version cannot be deleted: set another head first')
    if len(meta.get('versionList') or []) == 1:
        raise invalid('the only version of an item cannot be deleted: delete the item')
    meta['versionList'] = [one for one in meta['versionList'] if one.get('versionId') != version_id]
    for one in meta['versionList']:
        prev_list = one.get('versionIdPrevList') or []
        if version_id not in prev_list:
            continue
        out = []
        for prev in prev_list:
            for replacement in (version.get('versionIdPrevList') or []) if prev == version_id else [prev]:
                if replacement not in out:
                    out.append(replacement)
        one['versionIdPrevList'] = out
    _event_add(meta, {'eventType': 'versionDelete', 'time': time_stamp(), 'versionId': version_id})
    yaml_write_atomic(os.path.join(item_dir, 'item.yaml'), meta)
    file = os.path.join(item_dir, f'{version_id}.{meta.get("fileExt") or "yaml"}')
    if os.path.exists(file):
        os.remove(file)
    return meta


def _item_version_lock_set(item_dir: str, version_id: str, is_locked: bool, note: Optional[str] = None) -> dict:
    """the lock of one version (the asset layer's versionLockSet): a locked version is not rewritten in
    place and not removed; a save on a locked head makes a new version. note: its words, set with it"""
    meta = _item_meta(item_dir)
    if meta.get('isLocked'):
        raise invalid('the item is locked')
    version = next((one for one in meta.get('versionList') or [] if one.get('versionId') == version_id), None)
    if not version:
        raise not_found(f'the item has no version {version_id}')
    if note is not None:
        version['note'] = str(note)
    if bool(version.get('isLocked')) != bool(is_locked):
        version['isLocked'] = bool(is_locked)
        _event_add(meta, {'eventType': 'lock' if is_locked else 'unlock', 'time': time_stamp(), 'versionId': version_id})
    yaml_write_atomic(os.path.join(item_dir, 'item.yaml'), meta)
    return version


VERSION_ALIAS_LENGTH_MAX = 64


def version_alias_check(alias_input, version_list: List[dict], version_id: str) -> str:
    """an alias as it may be given to a version (react-doc main/doc_page_impl_asset.md#version-aliases,
    assetVersionAliasCheck of its src/lib/doc-asset-version.js): a text of 1 to 64 characters, trimmed,
    naming one version of its item alone, never the id of a version and never `head`; '' (or None) takes it
    away. Answers the alias; invalid with why it cannot be"""
    if alias_input is None:
        return ''
    if not isinstance(alias_input, str):
        raise invalid('an alias is a text')
    alias = alias_input.strip()
    if not alias:
        return ''
    if len(alias) > VERSION_ALIAS_LENGTH_MAX:
        raise invalid(f'an alias is at most {VERSION_ALIAS_LENGTH_MAX} characters')
    if alias == 'head':
        raise invalid('"head" names the head: it is no alias')
    if any(one.get('versionId') == alias for one in version_list):
        raise invalid(f'"{alias}" is the id of a version of the item')
    holder = next((one for one in version_list if one.get('alias') == alias and one.get('versionId') != version_id), None)
    if holder:
        raise invalid(f'the alias "{alias}" names the version {holder.get("versionId")} already')
    return alias


def version_id_resolve(version_list: List[dict], head: Optional[str], said) -> str:
    """the id of the version an id, `head` ('') or an alias names ('' when none does): assetVersionIdResolve
    of react-doc, so a version is named by its alias wherever it is named"""
    text = str(said or '')
    if text in ('', 'head'):
        return str(head or '')
    if any(one.get('versionId') == text for one in version_list):
        return text
    return next((str(one.get('versionId')) for one in version_list if one.get('alias') and one.get('alias') == text), '')


def _item_version_alias_set(item_dir: str, version_id: str, alias_input) -> dict:
    """the alias of one version given, changed or taken away (the asset layer's versionAliasSet): it names,
    it changes nothing of the version, so a locked version takes one; a locked item does not"""
    meta = _item_meta(item_dir)
    if meta.get('isLocked'):
        raise invalid('the item is locked')
    version = next((one for one in meta.get('versionList') or [] if one.get('versionId') == version_id), None)
    if not version:
        raise not_found(f'the item has no version {version_id}')
    alias = version_alias_check(alias_input, meta.get('versionList') or [], version_id)
    if (version.get('alias') or '') == alias:
        return version
    if alias:
        version['alias'] = alias
    else:
        version.pop('alias', None)
    _event_add(meta, {'eventType': 'versionAliasSet', 'time': time_stamp(), 'versionId': version_id})
    yaml_write_atomic(os.path.join(item_dir, 'item.yaml'), meta)
    return version


def _item_write_in_place(item_dir: str, text: str, dependency_list: Optional[List[dict]] = None) -> None:
    """the head of an item rewritten where it is (the asset layer's save mode inPlace): the entry, and
    an asset whose head is not locked (ObjectWriter.asset_write). A locked version is never rewritten.
    dependency_list: what the data depends on now (None: kept)"""
    meta = _item_meta(item_dir)
    head = meta.get('versionIdHead')
    if meta.get('isLocked') or any(one.get('versionId') == head and one.get('isLocked') for one in meta.get('versionList') or []):
        raise invalid('the head version is locked: it is never rewritten in place')
    text_write_atomic(os.path.join(item_dir, f'{head}.{meta.get("fileExt") or "yaml"}'), text)
    for version in meta.get('versionList') or []:
        if version.get('versionId') == head:
            version.update({'size': len(text.encode('utf-8')), 'hash': _hash_of(text)})
            if dependency_list is not None:
                version['dependencyList'] = list(dependency_list)
    _event_add(meta, {'eventType': 'updateInPlace', 'time': time_stamp(), 'versionId': head})
    yaml_write_atomic(os.path.join(item_dir, 'item.yaml'), meta)


def entry_text(name: str, type_id: str, description: str, metadata: dict) -> str:
    return yaml_dump({'name': name, 'type': type_id, 'description': description or '', 'metadata': metadata or {}})


def object_create(doc_dir: str, type_id: str, name: str, description: str = '', metadata: Optional[dict] = None,
                  writer: str = 'db-migration-tool') -> FrontendObject:
    """a new object in the doc page: its folder, its entry, then object.yaml, which makes it exist.
    writer: the program writing it, said in object.yaml and the note of the entry (this module is shared:
    zatelier-drawboard writes its projects with it)"""
    write_guard()
    with _lock:
        object_id, entry_id = id_new(), id_new()
        folder = os.path.join(object_folder_root(doc_dir), folder_name_of(object_id, name, type_id))
        try:
            _item_create(os.path.join(folder, ITEM_FOLDER, entry_id), entry_id, entry_text(name, type_id, description, metadata or {}), 'yaml',
                         {'ref': f'frontend:{object_id}', 'role': 'entry'}, f'created by {writer}')
            yaml_write_atomic(os.path.join(folder, 'object.yaml'), {'id': object_id, 'entry': entry_id},
                              header=OBJECT_HEADER.replace('db-migration-tool', writer))
        except Exception:
            shutil.rmtree(folder, ignore_errors=True)
            raise
        return FrontendObject(doc_dir, object_id)


class ObjectWriter:
    """the writes of one object. Each reads the object again when it is done (self.obj)"""

    def __init__(self, doc_dir: str, ref: str):
        self.doc_dir = doc_dir
        self.obj = FrontendObject(doc_dir, ref)

    def _reload(self) -> FrontendObject:
        self.obj = FrontendObject(self.doc_dir, self.obj.id)
        return self.obj

    # ---------- the entry
    def entry_set(self, name: Optional[str] = None, description: Optional[str] = None, metadata: Optional[dict] = None) -> FrontendObject:
        """the entry rewritten: a name, a description, keys of the metadata (None removes one). A new
        name renames the folder; the ids stay"""
        write_guard()
        with _lock:
            entry = dict(self.obj.entry)
            if name is not None:
                entry['name'] = name
            if description is not None:
                entry['description'] = description
            if metadata is not None:
                merged = dict(entry.get('metadata') or {})
                for key, value in metadata.items():
                    if value is None:
                        merged.pop(key, None)
                    else:
                        merged[key] = value
                entry['metadata'] = merged
            entry_dir = self.obj.item_dir_of(self.obj.entry_id)
            _item_write_in_place(entry_dir, entry_text(entry.get('name') or '', entry.get('type') or self.obj.type_id, entry.get('description') or '', entry.get('metadata') or {}))
            wanted = os.path.join(os.path.dirname(self.obj.dir), folder_name_of(self.obj.id, entry.get('name') or '', self.obj.type_id))
            if name is not None and wanted != self.obj.dir and not os.path.exists(wanted):
                os.rename(self.obj.dir, wanted)
            return self._reload()

    # ---------- the item lists
    def _list_file(self, partition: str) -> str:
        return os.path.join(self.obj.item_dir, partition, LIST_FILE) if partition else os.path.join(self.obj.item_dir, LIST_FILE)

    @staticmethod
    def _list_read(file: str) -> List[dict]:
        data = yaml_read(file, {}) or {}
        return [dict(record) for record in data.get('assetList') or []]

    @staticmethod
    def _list_write(file: str, record_list: List[dict]) -> None:
        yaml_write_atomic(file, {'assetList': record_list}, header=LIST_HEADER)

    # ---------- the assets
    def asset_create(self, kind: str, key: str, text: str, lang: str = 'yaml', name: str = '', path_list: Optional[List[str]] = None,
                     partition: str = 'main', group_path: str = '', note: str = '', manager: Optional[dict] = None,
                     dependency_list: Optional[List[dict]] = None) -> dict:
        """a new asset: the item in the folder of the object, declaring it, then its record in the
        list of its partition. manager: the item fully managing it ({ ref: asset:{store}/{itemId}, role? }).
        dependency_list: what its data depends on. Answers the record"""
        return self._asset_create(kind, key, name, path_list, partition, group_path,
                                  lambda item_dir, item_id: _item_create(item_dir, item_id, text, lang, {'ref': self.obj.ref}, note, manager,
                                                                         dependency_list=dependency_list))

    def asset_file_create(self, kind: str, key: str, data: bytes, content_type: str, file_ext: str, name: str = '',
                          partition: str = 'main', group_path: str = '', note: str = '', manager: Optional[dict] = None) -> dict:
        """a new asset whose data is a file: its bytes, with their content type and extension, in no language
        (an image a card of a drawing shows: react-doc main/doc_page_impl_asset.md#files-of-a-components-data).
        Answers the record"""
        return self._asset_create(kind, key, name, None, partition, group_path,
                                  lambda item_dir, item_id: _item_create(item_dir, item_id, '', '', {'ref': self.obj.ref}, note, manager,
                                                                         data=bytes(data), content_type=content_type, file_ext=file_ext))

    def _asset_create(self, kind: str, key: str, name: str, path_list: Optional[List[str]], partition: str, group_path: str, item_make) -> dict:
        write_guard()
        if not KEY_REGEX.match(key or ''):
            raise invalid(f'the key of an asset is letters, digits, "_", "." and "-": {key!r}')
        with _lock:
            if self.obj.record_of(key):
                raise conflict(f'the object {self.obj.name} has an asset {key} already')
            item_id = id_new()
            item_dir = os.path.join(self.obj.item_dir, partition, *[part for part in (group_path or kind).split('/') if part], item_id)
            item_make(item_dir, item_id)
            record = {'key': key, 'kind': kind, 'itemId': item_id}
            if name:
                record['name'] = name
            if path_list:
                record['pathList'] = list(path_list)
            file = self._list_file(partition)
            try:
                self._list_write(file, [*self._list_read(file), record])
            except Exception:
                shutil.rmtree(item_dir, ignore_errors=True)
                raise
            self._reload()
            return record

    def asset_update(self, key: str, text: str, note: str = '') -> dict:
        """a new version of an asset, its head from now on. Answers the version"""
        write_guard()
        with _lock:
            record = self.obj.record_of(key)
            folder = self.obj.item_dir_of(record['itemId']) if record else None
            if not folder:
                raise not_found(f'the object {self.obj.name} has no asset {key}')
            return _item_version_add(folder, text, note)

    def asset_write(self, key: str, text: str, note: str = '', dependency_list: Optional[List[dict]] = None) -> dict:
        """the asset written as the asset layer saves by default: its head rewritten in place, unless the
        head is locked, then a new version made from it. Answers { version, isNew }; unchanged text writes nothing.
        dependency_list: what the data depends on now (None: those of the head kept)"""
        write_guard()
        with _lock:
            folder = self._item_dir_require(key)
            meta = _item_meta(folder)
            head = meta.get('versionIdHead')
            current = next((one for one in meta.get('versionList') or [] if one.get('versionId') == head), None)
            if current and current.get('hash') == _hash_of(text):
                return {'version': current, 'isNew': False}
            if current and not current.get('isLocked'):
                _item_write_in_place(folder, text, dependency_list)
                return {'version': next(one for one in _item_meta(folder)['versionList'] if one.get('versionId') == head), 'isNew': False}
            return {'version': _item_version_add(folder, text, note, dependency_list), 'isNew': True}

    def asset_version_lock_set(self, key: str, version_id: str, is_locked: bool, note: Optional[str] = None) -> dict:
        write_guard()
        with _lock:
            return _item_version_lock_set(self._item_dir_require(key), version_id, is_locked, note)

    def asset_version_alias_set(self, key: str, version_id: str, alias) -> dict:
        write_guard()
        with _lock:
            return _item_version_alias_set(self._item_dir_require(key), version_id, alias)

    def _item_dir_require(self, key: str) -> str:
        record = self.obj.record_of(key)
        folder = self.obj.item_dir_of(record['itemId']) if record else None
        if not folder:
            raise not_found(f'the object {self.obj.name} has no asset {key}')
        return folder

    def asset_group_set(self, key: str, group_path: str, partition: str = '') -> str:
        """the folder of an asset's item moved into a group of the object's folder (made when missing, at any
        depth): its record, its id and its versions unchanged, since an item is found by its id wherever it
        lies (react-doc main/doc_page_impl_asset.md#group-folders). Answers where it lies now"""
        write_guard()
        with _lock:
            record = self.obj.record_of(key)
            folder = self.obj.item_dir_of(record['itemId']) if record else None
            if not folder:
                raise not_found(f'the object {self.obj.name} has no asset {key}')
            target = os.path.join(self.obj.item_dir, partition, *[part for part in str(group_path or '').split('/') if part], record['itemId'])
            if os.path.abspath(target) == os.path.abspath(folder):
                return folder
            if os.path.exists(target):
                raise conflict(f'the group {group_path} holds a folder {record["itemId"]} already')
            os.makedirs(os.path.dirname(target), exist_ok=True)
            os.rename(folder, target)
            self._reload()
            return target

    def asset_manager_set(self, key: str, manager: Optional[dict]) -> None:
        """the item fully managing an asset (None: none any more), written into its item.yaml with a
        metaSet event; the chain of managers is the caller's to keep from turning back"""
        write_guard()
        with _lock:
            folder = self._item_dir_require(key)
            meta = _item_meta(folder)
            manager = manager_normalize(manager)
            if manager and manager['ref'].endswith(f'/{meta.get("itemId")}'):
                raise invalid('an item does not manage itself')
            if manager:
                meta['manager'] = manager
            else:
                meta.pop('manager', None)
            _event_add(meta, {'eventType': 'metaSet', 'time': time_stamp()})
            yaml_write_atomic(os.path.join(folder, 'item.yaml'), meta)

    def asset_head_set(self, key: str, version_id: str) -> None:
        """the head of an asset moved to one of its versions: what every reader sees from now on"""
        write_guard()
        with _lock:
            _item_head_set(self._item_dir_require(key), version_id)

    def asset_version_remove(self, key: str, version_id: str) -> None:
        write_guard()
        with _lock:
            _item_version_remove(self._item_dir_require(key), version_id)

    def asset_meta_set(self, key: str, name: Optional[str] = None, path_list: Optional[List[str]] = None) -> None:
        write_guard()
        with _lock:
            record = self.obj.record_of(key)
            if not record:
                raise not_found(f'the object {self.obj.name} has no asset {key}')
            record_list = self._list_read(record['listFile'])
            for one in record_list:
                if one.get('key') == key:
                    if name is not None:
                        one['name'] = name
                    if path_list is not None:
                        one['pathList'] = list(path_list)
            self._list_write(record['listFile'], record_list)
            self._reload()

    def asset_remove(self, key: str) -> None:
        """an asset taken out: off its list, its item marked deleted (its files stay, as the asset layer
        deletes)"""
        write_guard()
        with _lock:
            record = self.obj.record_of(key)
            if not record:
                raise not_found(f'the object {self.obj.name} has no asset {key}')
            self._list_write(record['listFile'], [one for one in self._list_read(record['listFile']) if one.get('key') != key])
            folder = self.obj.item_dir_of(record['itemId'])
            if folder:
                meta = _item_meta(folder)
                meta['isDeleted'] = True
                _event_add(meta, {'eventType': 'delete', 'time': time_stamp()})
                yaml_write_atomic(os.path.join(folder, 'item.yaml'), meta)
            self._reload()

    def object_delete(self) -> None:
        """the object stops existing; its folder stays, saying so"""
        write_guard()
        with _lock:
            file = os.path.join(self.obj.dir, 'object.yaml')
            yaml_write_atomic(file, {'id': self.obj.id, 'entry': self.obj.entry_id, 'isDeleted': True}, header=OBJECT_HEADER)


def partition_ensure(obj: FrontendObject, partition: str) -> None:
    """the folder of a partition with its (empty) item list, so a record never lands above it"""
    file = os.path.join(obj.item_dir, partition, LIST_FILE)
    if not os.path.isfile(file):
        write_guard()
        dir_make(os.path.dirname(file))
        yaml_write_atomic(file, {'assetList': []}, header=LIST_HEADER)
