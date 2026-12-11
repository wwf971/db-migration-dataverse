"""A frontend object of a react-doc doc page, read from its folder (doc/dmt_impl_schema.md#reading-the-object).

The tool reads the object as react-doc keeps it on disk, without react-doc running
(react-doc main/doc_page_impl_obj_frontend.md#the-folder-of-an-object):

    {docPage}/.doc-page/object-frontend/{id}--{name}/
      object.yaml               id, entry
      type.yaml                 optional: the types it brings along
      item/
        {entryId}/              the entry: { name, type, description, metadata }
        **/item-list.yaml       the records { key, kind, itemId, name?, pathList? } of the assets below
        **/{itemId}/item.yaml   an asset item: versionIdHead, fileExt, versionList [{ versionId, hash }]
        **/{itemId}/{versionIdHead}.{fileExt}   its head

The migration schema is written through react-doc (dmt/docpage), where people edit it too. The
objects the tool alone writes (the object of a database, dmt/schema/database_object.py) are written
here, in the same files (dmt/schema/frontend_object_write.py).
"""
from __future__ import annotations

import json
import os
from typing import Dict, List, Optional

import yaml

from dmt.core.error import invalid, not_found
from dmt.util.fileio import text_read, yaml_parse, yaml_read

OBJECT_FOLDER = os.path.join('.doc-page', 'object-frontend')
ITEM_FOLDER = 'item'
LIST_FILE = 'item-list.yaml'


def object_folder_root(doc_dir: str) -> str:
    return os.path.join(doc_dir, OBJECT_FOLDER)


def object_list(doc_dir: str) -> List[dict]:
    """the objects with a folder of their own: { id, dir, entry, name, type }"""
    root = object_folder_root(doc_dir)
    out = []
    if not os.path.isdir(root):
        return out
    for name in sorted(os.listdir(root)):
        folder = os.path.join(root, name)
        meta = yaml_read(os.path.join(folder, 'object.yaml'), None)
        if not isinstance(meta, dict) or not meta.get('id') or meta.get('isDeleted'):
            continue
        if not name.startswith(f'{meta["id"]}--') and name != meta['id']:
            continue
        one = {'id': str(meta['id']), 'dir': folder, 'entry': str(meta.get('entry') or ''), 'name': '', 'type': ''}
        try:
            entry = FrontendObject.entry_read(folder, one['entry'])
            one['name'] = entry.get('name') or ''
            one['type'] = entry.get('type') or ''
        except Exception:
            pass
        out.append(one)
    return out


def object_ref_id(ref: str) -> str:
    text = str(ref or '')
    return text[len('frontend:'):] if text.startswith('frontend:') else text


class FrontendObject:
    def __init__(self, doc_dir: str, ref: str):
        object_id = object_ref_id(ref)
        found = next((one for one in object_list(doc_dir) if one['id'] == object_id), None)
        if not found:
            raise not_found(f'the doc page {doc_dir} has no frontend object {object_id}')
        self.doc_dir = doc_dir
        self.id = object_id
        self.ref = f'frontend:{object_id}'
        self.dir = found['dir']
        self.item_dir = os.path.join(self.dir, ITEM_FOLDER)
        self.entry_id = found['entry']
        self.entry = self.entry_read(self.dir, self.entry_id)
        self._item_dir_by_id = self._item_dir_index()
        self.asset_list = self._asset_list_read()
        self._record_by_key = {record['key']: record for record in self.asset_list}

    @property
    def name(self) -> str:
        return str(self.entry.get('name') or '')

    @property
    def type_id(self) -> str:
        return str(self.entry.get('type') or 'frontend.object')

    @staticmethod
    def entry_read(folder: str, entry_id: str) -> dict:
        item_dir = os.path.join(folder, ITEM_FOLDER)
        for root, dirs, files in os.walk(item_dir):
            if os.path.basename(root) == entry_id and 'item.yaml' in files:
                text = item_head_text(root)
                data = yaml.safe_load(text) if text else {}
                return data if isinstance(data, dict) else {}
        raise not_found(f'the entry {entry_id} of the object in {folder} is missing')

    def _item_dir_index(self) -> Dict[str, str]:
        out = {}
        for root, dirs, files in os.walk(self.item_dir):
            if 'item.yaml' in files:
                out[os.path.basename(root)] = root
                dirs[:] = []
        return out

    def _asset_list_read(self) -> List[dict]:
        """the records of every item list, the nearest list first by folder; a key or an item recorded
        twice keeps its first record"""
        list_file_list = []
        for root, dirs, files in os.walk(self.item_dir):
            if 'item.yaml' in files:
                dirs[:] = []
                continue
            dirs.sort()
            if LIST_FILE in files:
                list_file_list.append(os.path.join(root, LIST_FILE))
        out, key_seen, item_seen = [], set(), set()
        for file in sorted(list_file_list):
            data = yaml_read(file, {}) or {}
            rel = os.path.relpath(os.path.dirname(file), self.item_dir)
            partition = '' if rel == '.' else rel.split(os.sep)[0]
            # the folder of the list recording it, under the item folder: its partition, or a folder
            # inside one holding a list of its own (the workspace object: an example, example/{instance})
            folder = '' if rel == '.' else rel.replace(os.sep, '/')
            for record in data.get('assetList') or []:
                key, item_id = record.get('key'), record.get('itemId')
                if not key or not item_id or key in key_seen or item_id in item_seen:
                    continue
                key_seen.add(key)
                item_seen.add(item_id)
                out.append({**record, 'pathList': list(record.get('pathList') or []), 'partition': partition, 'folder': folder, 'listFile': file})
        return out

    def asset_text(self, item_id: str) -> Optional[str]:
        folder = self._item_dir_by_id.get(item_id)
        return item_head_text(folder) if folder else None

    def item_dir_of(self, item_id: str) -> Optional[str]:
        return self._item_dir_by_id.get(item_id)

    def record_of(self, key: str) -> Optional[dict]:
        return self._record_by_key.get(key)

    def data_of(self, key: str):
        """the data of the head of an asset by its key (yaml or json, by its language); None when the
        object has no such asset or its item is gone"""
        record = self.record_of(key)
        folder = self._item_dir_by_id.get(record['itemId']) if record else None
        return item_data_read(folder) if folder else None

    def version_list_of(self, key: str) -> List[dict]:
        """the versions of an asset, the head first: [{ versionId, time, note, alias?, size, hash, isHead, isLocked }]
        (alias: the name a person gave it, react-doc main/doc_page_impl_asset.md#version-aliases)"""
        record = self.record_of(key)
        folder = self._item_dir_by_id.get(record['itemId']) if record else None
        if not folder:
            return []
        meta = yaml_read(os.path.join(folder, 'item.yaml'), {}) or {}
        head = meta.get('versionIdHead')
        out = [{'versionId': one.get('versionId'), 'time': one.get('time'), 'note': one.get('note') or '', 'size': one.get('size'),
                'hash': one.get('hash'), 'isHead': one.get('versionId') == head, 'isLocked': bool(one.get('isLocked')),
                'versionIdPrevList': list(one.get('versionIdPrevList') or []), **({'alias': one['alias']} if one.get('alias') else {})}
               for one in meta.get('versionList') or []]
        return list(reversed(out))

    def asset_head(self, item_id: str) -> dict:
        """{ versionId, hash, isDeleted } of an item's head, for the provenance of a plan"""
        folder = self._item_dir_by_id.get(item_id)
        if not folder:
            return {'status': 'missing'}
        meta = yaml_read(os.path.join(folder, 'item.yaml'), {}) or {}
        head = meta.get('versionIdHead')
        version = next((one for one in meta.get('versionList') or [] if one.get('versionId') == head), {})
        return {'status': 'deleted' if meta.get('isDeleted') else 'found', 'versionId': head, 'hash': version.get('hash')}

    def item_list(self, kind_list: Optional[List[str]] = None) -> List[dict]:
        """the assets with their data: [{ key, kind, path, name, itemId, partition, data, head }]"""
        out = []
        for record in self.asset_list:
            if kind_list and record.get('kind') not in kind_list:
                continue
            head = self.asset_head(record['itemId'])
            if head.get('status') != 'found':
                out.append({**self._view(record), 'status': head.get('status'), 'data': None, 'head': head})
                continue
            try:
                data = item_data_read(self._item_dir_by_id[record['itemId']])
            except (yaml.YAMLError, ValueError) as error:
                raise invalid(f'the asset {record["key"]} cannot be read: {error}')
            out.append({**self._view(record), 'status': 'found', 'data': data, 'head': head})
        return out

    @staticmethod
    def _view(record: dict) -> dict:
        path_list = record.get('pathList') or []
        return {'key': record['key'], 'kind': record.get('kind'), 'itemId': record['itemId'], 'name': record.get('name') or '',
                'path': path_list[0] if path_list else '', 'pathList': path_list, 'partition': record.get('partition') or ''}

    def describe(self) -> dict:
        return {'id': self.id, 'ref': self.ref, 'name': self.name, 'type': self.type_id, 'dir': self.dir,
                'description': self.entry.get('description') or '', 'assetCount': len(self.asset_list),
                'partitionList': sorted({one['partition'] for one in self.asset_list if one['partition']})}


def item_head_file(item_dir: str) -> Optional[str]:
    """the file holding the head of an item, or None"""
    meta = yaml_read(os.path.join(item_dir, 'item.yaml'), {}, is_shared=True) or {}
    head = meta.get('versionIdHead')
    if not head:
        return None
    file = os.path.join(item_dir, f'{head}.{meta.get("fileExt") or "yaml"}')
    return file if os.path.isfile(file) else None


# the data of a head already read, by its file as it stands: a large item (the schema of a whole
# database) is parsed once per process, and again only when its file changed
_data_cache: Dict[str, tuple] = {}
# a workspace is many small items (a plan, each of its actions, each table map of a schema) beside
# a few large ones (the reading of a database): kept by how much they hold, not by how many they are
_DATA_CACHE_MAX = 4096
_DATA_CACHE_SIZE_MAX = 384 * 1024 * 1024


def item_data_read(item_dir: str):
    """the data of the head of an item: json for an item in json, yaml otherwise ({} for an empty one).
    What is answered is shared: to be read, not changed"""
    file = item_head_file(item_dir)
    if not file:
        return {}
    stat = os.stat(file)
    stamp = (stat.st_mtime_ns, stat.st_size)
    cached = _data_cache.get(file)
    if cached and cached[0] == stamp:
        return cached[1]
    text = text_read(file)
    if file.endswith('.json'):
        data = json.loads(text) if text.strip() else {}
    else:
        data = yaml_parse(text) if text.strip() else {}
    _data_cache.pop(file, None)
    while _data_cache and (len(_data_cache) >= _DATA_CACHE_MAX or sum(one[0][1] for one in _data_cache.values()) + stat.st_size > _DATA_CACHE_SIZE_MAX):
        _data_cache.pop(next(iter(_data_cache)))
    _data_cache[file] = (stamp, data)
    return data


def item_head_text(item_dir: str) -> Optional[str]:
    meta = yaml_read(os.path.join(item_dir, 'item.yaml'), {}) or {}
    head = meta.get('versionIdHead')
    if not head:
        return None
    ext = meta.get('fileExt') or 'yaml'
    file = os.path.join(item_dir, f'{head}.{ext}')
    if not os.path.isfile(file):
        return None
    return text_read(file)
