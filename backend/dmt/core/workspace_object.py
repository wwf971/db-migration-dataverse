"""The workspace object (doc/dmt_core.md#where-it-is-kept, doc/dmt_impl_project.md#the-workspace-object):
every resource of a workspace is data items of one frontend object of its doc page, of the type
db-migration.workspace, written by the tool itself in the files of react-doc's asset layer.

    {workspace}/doc/.doc-page/object-frontend/{id}--{name}/
      item/{entryId}/               the entry: name, type, description, metadata (summaries of readings)
      item/example/                 partition example: what the example made (kept by git)
      item/real/                    partition real: what a person made (kept out of git; the default)
        item-list.yaml              the records: key, kind, itemId, name, pathList
        {kind}/{itemId}/            an item: item.yaml, a file per version

A resource is one item (or a few, under its key: {db}.canvas.{id}, {schema}.table.{t}); its key is its
id; it is an example because it lies in the partition example. Relations are written by key.
"""
from __future__ import annotations

import json
import os
import time
from typing import Any, Dict, List, Optional

from dmt.core.error import invalid, not_found
from dmt.schema.frontend_object import FrontendObject, item_data_read, object_list
from dmt.schema.frontend_object_write import ObjectWriter, object_create, partition_ensure, write_count
from dmt.util.fileio import yaml_dump, yaml_read

TYPE_WORKSPACE = 'db-migration.workspace'
PARTITION_EXAMPLE = 'example'
PARTITION_REAL = 'real'
PARTITION_LIST = [PARTITION_EXAMPLE, PARTITION_REAL]
PARTITION_DEFAULT = PARTITION_REAL
# how long the object is taken as read before another process's writes are looked for again
SIGNATURE_CHECK_SECOND = 0.05


def partition_of_flag(is_example: Any) -> str:
    return PARTITION_EXAMPLE if is_example else PARTITION_DEFAULT


def text_of(data: Any, lang: str) -> str:
    if lang == 'json':
        return json.dumps(data, ensure_ascii=False, indent=1, sort_keys=False) + '\n'
    return yaml_dump(data)


class WorkspaceObject:
    """the workspace object of a project, read once and read again after each write"""

    def __init__(self, project):
        self.project = project
        self._obj: Optional[FrontendObject] = None
        self._is_read = False
        self._signature = None
        self._time_checked = 0.0
        self._write_count = -1

    # ---------- the object
    @property
    def ref(self) -> str:
        return str(self.project.data.get('workspaceObject') or '')

    @property
    def obj(self) -> Optional[FrontendObject]:
        """the object, or None while nothing was written; read again when another process (or another
        project instance) wrote its lists or its entry since. Whether one did is looked at when this
        process began a write (write_count: at once), and for another process once in a while, not at
        every use: a call of the apis asks for the object hundreds of times, and looking is a scan
        of its folders"""
        if self._is_read and self._obj is not None:
            now = time.monotonic()
            count = write_count()
            if count != self._write_count or now - self._time_checked >= SIGNATURE_CHECK_SECOND:
                self._time_checked = now
                self._write_count = count
                if self._signature_of(self._obj) != self._signature:
                    self._is_read = False
        if not self._is_read:
            self._is_read = True
            self._obj = self._find()
            self._signature = self._signature_of(self._obj) if self._obj else None
            self._time_checked = time.monotonic()
            self._write_count = write_count()
        return self._obj

    @staticmethod
    def _signature_of(obj: FrontendObject) -> tuple:
        """what changes when an item is recorded or the entry rewritten: the item lists of the
        partitions (where the tool records), the entry, object.yaml"""
        out = []
        file_list = [os.path.join(obj.dir, 'object.yaml'), os.path.join(obj.item_dir, 'item-list.yaml')]
        entry_dir = obj.item_dir_of(obj.entry_id)
        if entry_dir:
            file_list.append(os.path.join(entry_dir, 'item.yaml'))
        try:
            for entry in os.scandir(obj.item_dir):
                if entry.is_dir():
                    file_list.append(os.path.join(entry.path, 'item-list.yaml'))
        except OSError:
            pass
        for file in sorted(file_list):
            try:
                stat = os.stat(file)
                out.append((file, stat.st_mtime_ns, stat.st_size))
            except OSError:
                out.append((file, 0, 0))
        return tuple(out)

    def _find(self) -> Optional[FrontendObject]:
        doc_dir = self.project.doc_dir
        if self.ref:
            try:
                return FrontendObject(doc_dir, self.ref)
            except Exception:
                pass
        # the project file lost its line (copied by hand): the one object of the type in the doc page
        found = next((one for one in object_list(doc_dir) if one['type'] == TYPE_WORKSPACE), None)
        if found:
            obj = FrontendObject(doc_dir, found['id'])
            self.project.update({'workspaceObject': obj.ref})
            return obj
        return None

    def writer(self) -> ObjectWriter:
        """the writes of the object, which is made by the first one"""
        if not self.obj:
            created = object_create(self.project.doc_dir, TYPE_WORKSPACE, self.project.name or 'Workspace',
                                    'The resources of the workspace of db-migration-tool: databases, connections, pools, '
                                    'migration schemas, plans, executions, diagrams (doc/dmt_core.md)', {'format': 'dmt.workspace/1'})
            for partition in PARTITION_LIST:
                partition_ensure(created, partition)
            self.project.update({'workspaceObject': created.ref})
            self._obj = created
        return ObjectWriter(self.project.doc_dir, self._obj.id)

    def reread(self, writer: Optional[ObjectWriter] = None) -> None:
        if writer is not None:
            self._obj = writer.obj
            self._is_read = True
            self._signature = self._signature_of(self._obj)
            self._time_checked = time.monotonic()
            self._write_count = write_count()
        else:
            self._is_read = False
            self._obj = None

    @property
    def metadata(self) -> dict:
        return dict((self.obj.entry.get('metadata') or {}) if self.obj else {})

    def metadata_set(self, patch: dict) -> None:
        writer = self.writer()
        writer.entry_set(metadata=patch)
        self.reread(writer)

    # ---------- the records
    def records(self, kind: Optional[str] = None) -> List[dict]:
        if not self.obj:
            return []
        return [one for one in self.obj.asset_list if kind is None or one.get('kind') == kind]

    def record(self, key: str) -> Optional[dict]:
        return self.obj.record_of(key) if self.obj else None

    def has(self, key: str) -> bool:
        return self.record(key) is not None

    def partition_of(self, key: str) -> str:
        record = self.record(key)
        if not record:
            raise not_found(f'the workspace has no item {key}')
        return record.get('partition') or PARTITION_DEFAULT

    def is_example(self, key: str) -> bool:
        record = self.record(key)
        return bool(record) and record.get('partition') == PARTITION_EXAMPLE

    def data(self, key: str) -> Any:
        """the head of an item, parsed (shared: read it, do not change it); None when absent"""
        record = self.record(key)
        if not record:
            return None
        folder = self.obj.item_dir_of(record['itemId'])
        return item_data_read(folder) if folder else None

    def data_copy(self, key: str) -> Any:
        data = self.data(key)
        return json.loads(json.dumps(data)) if data is not None else None

    def item_dir(self, key: str) -> Optional[str]:
        record = self.record(key)
        return self.obj.item_dir_of(record['itemId']) if record else None

    def version_list(self, key: str) -> List[dict]:
        return self.obj.version_list_of(key) if self.has(key) else []

    def version_head(self, key: str) -> Optional[str]:
        folder = self.item_dir(key)
        if not folder:
            return None
        return (yaml_read(os.path.join(folder, 'item.yaml'), {}) or {}).get('versionIdHead')

    def data_of_version(self, key: str, version_id: Optional[str] = None) -> Any:
        """the data of one version of an item (the head without one)"""
        folder = self.item_dir(key)
        if not folder:
            raise not_found(f'the workspace has no item {key}')
        meta = yaml_read(os.path.join(folder, 'item.yaml'), {}) or {}
        chosen = version_id or meta.get('versionIdHead')
        file = os.path.join(folder, f'{chosen}.{meta.get("fileExt") or "yaml"}')
        if not os.path.isfile(file):
            raise not_found(f'the item {key} has no version {chosen}')
        with open(file, 'r', encoding='utf-8') as f:
            text = f.read()
        if file.endswith('.json'):
            return json.loads(text) if text.strip() else {}
        import yaml
        return yaml.safe_load(text) if text.strip() else {}

    # ---------- the writes
    def put(self, kind: str, key: str, data: Any, partition: Optional[str] = None, lang: str = 'yaml', name: Optional[str] = None,
            path_list: Optional[List[str]] = None, note: str = '') -> dict:
        """an item written: made when absent (in the partition named, else the default), else a new
        version when its text changed. Answers { key, versionId, isChanged }"""
        text = text_of(data, lang)
        writer = self.writer()
        record = writer.obj.record_of(key)
        if record is None:
            partition = partition or PARTITION_DEFAULT
            if partition not in PARTITION_LIST:
                raise invalid(f'the workspace object has the partitions {PARTITION_LIST}, not {partition}')
            partition_ensure(writer.obj, partition)
            writer.asset_create(kind, key, text, lang=lang, name=name or '', path_list=path_list, partition=partition, note=note or 'made')
            self.reread(writer)
            return {'key': key, 'versionId': self.version_head(key), 'isChanged': True}
        if record.get('kind') != kind:
            raise invalid(f'the item {key} is a {record.get("kind")}, not a {kind}')
        folder = writer.obj.item_dir_of(record['itemId'])
        head_before = (yaml_read(os.path.join(folder, 'item.yaml'), {}) or {}).get('versionIdHead') if folder else None
        version = writer.asset_update(key, text, note=note or 'changed')
        if (name is not None and name != (record.get('name') or '')) or (path_list is not None and list(path_list) != list(record.get('pathList') or [])):
            writer.asset_meta_set(key, name=name, path_list=path_list)
        self.reread(writer)
        version_id = (version or {}).get('versionId') if isinstance(version, dict) else None
        head = self.version_head(key)
        return {'key': key, 'versionId': head, 'isChanged': bool(version_id) and head != head_before}

    def head_set(self, key: str, version_id: str) -> None:
        writer = self.writer()
        writer.asset_head_set(key, version_id)
        self.reread(writer)

    def version_remove(self, key: str, version_id: str) -> None:
        writer = self.writer()
        writer.asset_version_remove(key, version_id)
        self.reread(writer)

    def remove(self, key: str) -> None:
        """off its list, marked deleted: its files stay, as the asset layer deletes"""
        if not self.has(key):
            raise not_found(f'the workspace has no item {key}')
        writer = self.writer()
        writer.asset_remove(key)
        self.reread(writer)

    def remove_prefix(self, prefix: str) -> List[str]:
        """every item under a key (a schema and its maps): the keys removed"""
        key_list = [one['key'] for one in self.records() if one['key'].startswith(prefix)]
        if key_list:
            writer = self.writer()
            for key in key_list:
                writer.asset_remove(key)
            self.reread(writer)
        return key_list

    def partition_clear(self, partition: str) -> int:
        """a whole partition emptied, its items and their versions gone from the disk (the example
        removed): unlike remove, nothing is kept marked deleted, since what a partition holds is
        managed as a whole. Answers how many items it held"""
        if partition not in PARTITION_LIST:
            raise invalid(f'the workspace object has the partitions {PARTITION_LIST}, not {partition}')
        if not self.obj:
            return 0
        from dmt.schema.frontend_object_write import write_guard
        write_guard()
        count = sum(1 for one in self.obj.asset_list if one.get('partition') == partition)
        folder = os.path.join(self.obj.item_dir, partition)
        if os.path.isdir(folder):
            import shutil
            shutil.rmtree(folder)
        writer = self.writer()
        partition_ensure(writer.obj, partition)
        self.reread()
        return count

    def partition_dir(self, partition: str) -> str:
        """the folder of a partition (a data folder of the workspace), '' while the object is not made"""
        return os.path.join(self.obj.item_dir, partition) if self.obj else ''

    def describe(self) -> dict:
        if not self.obj:
            return {'ref': '', 'name': '', 'partitionList': PARTITION_LIST, 'itemCount': 0}
        count: Dict[str, int] = {}
        for one in self.obj.asset_list:
            count[one.get('partition') or ''] = count.get(one.get('partition') or '', 0) + 1
        return {'ref': self.obj.ref, 'name': self.obj.name, 'dir': self.obj.dir, 'partitionList': PARTITION_LIST, 'itemCountByPartition': count}
