"""The workspace object (doc/dmt_core.md#where-it-is-kept, doc/dmt_impl_project.md#the-workspace-object):
every resource of a workspace is data items of one frontend object of its doc page, of the type
db-migration.workspace, written by the tool itself in the files of react-doc's asset layer.

    {workspace}/doc/.doc-page/object-frontend/{id}--{name}/
      item/{entryId}/               the entry: name, type, description, metadata (summaries of readings)
      item/real/                    partition real: what a person made (kept out of git; the default)
        item-list.yaml              the records: key, kind, itemId, name, pathList
        {kind}/{itemId}/            an item: item.yaml, a file per version
      item/example/                 partition example (kept by git): one folder per example instance
        {type}-{n}/                 an instance (small-1, medium-2): its own item list, its items
          item-list.yaml
          {kind}/{itemId}/
      item/external/                partition external (kept out of git): one folder per file opened
        {id}/                       as External, its items while it is open

**The data folder of an item** is where its record lies: the partition real, the folder of an
example instance inside the partition example (example/small-1), or the folder of a file opened as
External inside the partition external (external/{id}: the items of the file while it is open, the
file staying the truth; dmt/file/file_external.py). In this tool the partition of a
record means that folder (records(), record(): 'partition'), so whatever is made from a resource is
written into the same folder, and its run data into run/{folder}/. An item never leaves its folder:
the folder of an example item says, whatever became of the item, that it is an example, of which type
and of which instance, and removing the instance is removing its folder (folder_clear).

A resource is one item (or a few, under its key: {db}.canvas.{id}, {schema}.table.{t}); its key is its
id. Relations are written by key, and every write passes the rule of the data folders
(dmt/core/isolation.py): an example relates only to the resources of its own instance.
"""
from __future__ import annotations

import json
import os
import re
import time
from typing import Any, Dict, List, Optional

from dmt.core.error import invalid, not_found
from dmt.schema.frontend_object import FrontendObject, item_data_read, object_list
from dmt.schema.frontend_object_write import ObjectWriter, object_create, partition_ensure, write_count
from dmt.util.fileio import yaml_dump, yaml_read

TYPE_WORKSPACE = 'db-migration.workspace'
PARTITION_EXAMPLE = 'example'
PARTITION_REAL = 'real'
# the files opened as External, a data folder each (external/{id}): dmt/file/file_external.py
PARTITION_EXTERNAL = 'external'
PARTITION_LIST = [PARTITION_EXAMPLE, PARTITION_REAL]
PARTITION_DEFAULT = PARTITION_REAL
FOLDER_REAL = PARTITION_REAL
# an instance of a type of example: {type}-{n} (small-1, medium-2), its data folder example/{instance}
EXAMPLE_INSTANCE_REGEX = re.compile(r'^([a-z][a-z0-9]*)-([1-9][0-9]{0,3})$')
# how long the object is taken as read before another process's writes are looked for again
SIGNATURE_CHECK_SECOND = 0.05
# how many api calls this process began (dmt/api/registry.py api_call: call_begin): an object kept read is
# looked at again at the start of every call, so a call sees whatever another process wrote before it was
# made, at once: the Rust backend passing on the calls it does not answer (doc/dmt_impl_rust.md#passing-on)
# writes, and the next call reads it here
_call_count = 0


def call_begin() -> None:
    """a call of the apis begins: what another process wrote since is looked for at the next read"""
    global _call_count
    _call_count += 1


def folder_is_example(folder: Any) -> bool:
    """whether a data folder is example data: an instance (example/small-1), or the partition example itself"""
    text = str(folder or '')
    return text == PARTITION_EXAMPLE or text.startswith(PARTITION_EXAMPLE + '/')


def example_folder(instance: str) -> str:
    return f'{PARTITION_EXAMPLE}/{instance}'


def example_instance_parse(instance: Any) -> Optional[dict]:
    """{ instance, type, number } of the id of an example instance (small-1); None when it is no such id"""
    found = EXAMPLE_INSTANCE_REGEX.match(str(instance or ''))
    return {'instance': found.group(0), 'type': found.group(1), 'number': int(found.group(2))} if found else None


def example_of_folder(folder: Any) -> Optional[dict]:
    """{ instance, type, number, folder } of the data folder of an example instance; None for any other"""
    text = str(folder or '')
    if not text.startswith(PARTITION_EXAMPLE + '/'):
        return None
    found = example_instance_parse(text.split('/', 1)[1])
    return {**found, 'folder': text} if found else None


def folder_is_external(folder: Any) -> bool:
    """whether a data folder is that of a file opened as External (external/{id})"""
    text = str(folder or '')
    return text.startswith(PARTITION_EXTERNAL + '/') and len(text) > len(PARTITION_EXTERNAL) + 1


def folder_check(folder: Any) -> str:
    """a data folder an item may be written into: real, the folder of an example instance, or that of a
    file opened as External"""
    text = str(folder or FOLDER_REAL)
    if text == FOLDER_REAL or example_of_folder(text) or (folder_is_external(text) and re.match(r'^[a-z0-9]+$', text.split('/', 1)[1])):
        return text
    raise invalid(f'an item lies in the data folder {FOLDER_REAL}, in that of an example instance ({PARTITION_EXAMPLE}/{{type}}-{{n}}) '
                  f'or in that of a file opened ({PARTITION_EXTERNAL}/{{id}}), not in {text}')


def _partition_as_folder(obj: Optional[FrontendObject]) -> Optional[FrontendObject]:
    """the records of the object say their data folder as their partition (the docstring above)"""
    if obj is not None:
        for record in obj.asset_list:
            record['partition'] = record.get('folder') or record.get('partition') or PARTITION_DEFAULT
    return obj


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
        self._call_count = -1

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
            if count != self._write_count or _call_count != self._call_count or now - self._time_checked >= SIGNATURE_CHECK_SECOND:
                self._time_checked = now
                self._write_count = count
                self._call_count = _call_count
                if self._signature_of(self._obj) != self._signature:
                    self._is_read = False
        if not self._is_read:
            self._is_read = True
            self._obj = _partition_as_folder(self._find())
            self._signature = self._signature_of(self._obj) if self._obj else None
            self._time_checked = time.monotonic()
            self._write_count = write_count()
            self._call_count = _call_count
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
                    # an example instance and a file opened as External are folders of their own below
                    # (example/{instance}, external/{id}), written by another window too
                    if entry.name in (PARTITION_EXAMPLE, PARTITION_EXTERNAL):
                        for inner in os.scandir(entry.path):
                            if inner.is_dir():
                                file_list.append(os.path.join(inner.path, 'item-list.yaml'))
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
                                    'migration plans, executions, migration check plans, diagrams (doc/dmt_core.md)', {'format': 'dmt.workspace/1'})
            for partition in PARTITION_LIST:
                partition_ensure(created, partition)
            self.project.update({'workspaceObject': created.ref})
            self._obj = created
        return ObjectWriter(self.project.doc_dir, self._obj.id)

    def reread(self, writer: Optional[ObjectWriter] = None) -> None:
        if writer is not None:
            self._obj = _partition_as_folder(writer.obj)
            self._is_read = True
            self._signature = self._signature_of(self._obj)
            self._time_checked = time.monotonic()
            self._write_count = write_count()
            self._call_count = _call_count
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

    def folder_of(self, key: str) -> str:
        """the data folder of an item: real, or example/{instance}"""
        record = self.record(key)
        if not record:
            raise not_found(f'the workspace has no item {key}')
        return record.get('partition') or PARTITION_DEFAULT

    def is_example(self, key: str) -> bool:
        record = self.record(key)
        return bool(record) and folder_is_example(record.get('partition'))

    def record_of_path(self, path: str) -> Optional[dict]:
        """the record of the item a path names (its pathList: /database/{id}/canvas/{id})"""
        for record in self.records():
            if path in (record.get('pathList') or []):
                return record
        return None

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
            path_list: Optional[List[str]] = None, note: str = '', mode: str = 'version', is_note_exact: bool = False) -> dict:
        """an item written: made when absent (in the data folder named, else real), else a new version
        when its text changed (mode version), or its head rewritten where it is (mode in-place, the asset
        layer's save in place: a new version only when the head is locked). Answers { key, versionId,
        isChanged }. Every write passes the rule of the data folders: what it names lies in its own
        folder when either is an example (dmt/core/isolation.py). is_note_exact: the note of a version made
        is the one given, even empty (else a word of the tool: made, changed)"""
        if mode not in ('version', 'in-place'):
            raise invalid(f'an item is written as a new version or in place, not {mode}')
        text = text_of(data, lang)
        before = self.record(key)
        folder = (before.get('partition') or PARTITION_DEFAULT) if before else folder_check(partition)
        if not before and folder_is_external(folder):
            # the folder of a file holds its resource alone: what is made from it lies in your data
            from dmt.file.file_external import folder_holds
            if not folder_holds(self.project, folder, key):
                folder = FOLDER_REAL
        from dmt.core.isolation import isolation_check
        isolation_check(self.project, kind, key, data, folder)
        writer = self.writer()
        record = writer.obj.record_of(key)
        if record is None:
            partition = folder
            partition_ensure(writer.obj, partition)
            writer.asset_create(kind, key, text, lang=lang, name=name or '', path_list=path_list, partition=partition, note=note if is_note_exact else (note or 'made'))
            self.reread(writer)
            return {'key': key, 'versionId': self.version_head(key), 'isChanged': True}
        if record.get('kind') != kind:
            raise invalid(f'the item {key} is a {record.get("kind")}, not a {kind}')
        folder = writer.obj.item_dir_of(record['itemId'])
        head_before = (yaml_read(os.path.join(folder, 'item.yaml'), {}) or {}).get('versionIdHead') if folder else None
        said = note if is_note_exact else (note or 'changed')
        if mode == 'in-place':
            version = writer.asset_write(key, text, note=said)['version']
        else:
            version = writer.asset_update(key, text, note=said)
        if (name is not None and name != (record.get('name') or '')) or (path_list is not None and list(path_list) != list(record.get('pathList') or [])):
            writer.asset_meta_set(key, name=name, path_list=path_list)
        self.reread(writer)
        version_id = (version or {}).get('versionId') if isinstance(version, dict) else None
        head = self.version_head(key)
        return {'key': key, 'versionId': head, 'isChanged': bool(version_id) and head != head_before}

    def meta_set(self, key: str, name: Optional[str] = None, path_list: Optional[List[str]] = None) -> None:
        """what the list says of an item (its name, its paths), its versions left as they are"""
        record = self.record(key)
        if not record:
            raise not_found(f'the workspace has no item {key}')
        if (name is None or name == (record.get('name') or '')) and (path_list is None or list(path_list) == list(record.get('pathList') or [])):
            return
        writer = self.writer()
        writer.asset_meta_set(key, name=name, path_list=path_list)
        self.reread(writer)

    def version_lock_set(self, key: str, version_id: str, is_locked: bool, note: Optional[str] = None) -> None:
        """a version of an item kept as it was (locked: never rewritten in place, never removed), or no
        longer"""
        writer = self.writer()
        writer.asset_version_lock_set(key, version_id, is_locked, note)
        self.reread(writer)

    def version_alias_set(self, key: str, version_id: str, alias) -> dict:
        """the alias of a version of an item given ('' or None: taken away): a name for people, as a tag
        names a commit, changing nothing of the version (react-doc main/doc_page_impl_asset.md#version-aliases)"""
        writer = self.writer()
        version = writer.asset_version_alias_set(key, version_id, alias)
        self.reread(writer)
        return version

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
        """every item under a key (a plan and its tables, maps and versions): the keys removed"""
        key_list = [one['key'] for one in self.records() if one['key'].startswith(prefix)]
        if key_list:
            writer = self.writer()
            for key in key_list:
                writer.asset_remove(key)
            self.reread(writer)
        return key_list

    def folder_clear(self, folder: str) -> int:
        """the data folder of an example instance (or of a file opened as External) taken away whole, its
        items and their versions gone from the disk, whatever was changed, made or removed in it since:
        unlike remove, nothing is kept marked deleted, since what such a folder holds is managed as a
        whole (a file keeps what it holds itself). Answers how many items it held"""
        if not example_of_folder(folder) and not folder_is_external(folder):
            raise invalid(f'only the data folder of an example instance, or of a file opened as External, is taken away whole, not {folder}')
        if not self.obj:
            return 0
        from dmt.schema.frontend_object_write import write_guard
        write_guard()
        count = sum(1 for one in self.records() if one.get('partition') == folder)
        path = os.path.join(self.obj.item_dir, *folder.split('/'))
        if os.path.isdir(path):
            import shutil
            shutil.rmtree(path)
        self.reread()
        return count

    # ---------- files opened as External (dmt/file/file_external.py, doc/dmt_impl_file.md#external)
    def is_external(self, key: str) -> bool:
        """whether a key lies in a file opened as External: the resource of the file, or a part of it
        (a key not written yet is of the file of the resource it is under)"""
        record = self.record(key) or self.record(str(key or '').split('.', 1)[0])
        return bool(record) and folder_is_external(record.get('partition'))

    def external_of(self, key: str) -> Optional[dict]:
        """the file a key lies in, as it is now: { id, path, fileName, folder, container, kind, key, name,
        resourcePath, isUnsaved, isChangedOnDisk, isMissing, tempPath, backPath, hasBack, ... }; None
        when it lies in none"""
        if not self.is_external(key):
            return None
        from dmt.file.file_external import file_state
        return file_state(self.project, key)

    def external_save(self, key: str, path: Optional[str] = None, container: Optional[str] = None, is_overwrite: bool = False) -> dict:
        """the file of the resource written from what it is now (a draft folded in), the file before kept
        as {stem}-back{ext}, its temp removed; path: Save As, the resource following that file"""
        from dmt.file.file_external import file_save
        return file_save(self.project, key, path=path, container=container, is_overwrite=is_overwrite)

    def external_discard(self, key: str) -> dict:
        """what is not saved thrown away: the items read again from the file"""
        from dmt.file.file_external import file_discard
        return file_discard(self.project, key)

    def external_close(self, key: str, is_discarded: bool = False) -> dict:
        """the file forgotten here and its data folder taken away; refused with changes not saved unless
        is_discarded"""
        from dmt.file.file_external import file_close
        return file_close(self.project, key, is_discarded=is_discarded)

    def external_sync(self) -> None:
        """the temp files of the files open, after writes (the api registry calls it after a call that wrote)"""
        from dmt.file.file_external import external_sync, registry_list
        if registry_list(self.project):
            external_sync(self.project)

    def folder_dir(self, folder: str) -> str:
        """where a data folder lies on the disk, '' while the object is not made"""
        return os.path.join(self.obj.item_dir, *folder.split('/')) if self.obj else ''

    def example_folder_list(self) -> List[str]:
        """the instance folders of the partition example on the disk, whatever they hold"""
        if not self.obj:
            return []
        root = os.path.join(self.obj.item_dir, PARTITION_EXAMPLE)
        try:
            name_list = sorted(entry.name for entry in os.scandir(root) if entry.is_dir())
        except OSError:
            return []
        return [example_folder(name) for name in name_list if example_instance_parse(name)]

    def describe(self) -> dict:
        if not self.obj:
            return {'ref': '', 'name': '', 'partitionList': PARTITION_LIST, 'itemCount': 0}
        count: Dict[str, int] = {}
        for one in self.obj.asset_list:
            count[one.get('partition') or ''] = count.get(one.get('partition') or '', 0) + 1
        return {'ref': self.obj.ref, 'name': self.obj.name, 'dir': self.obj.dir, 'partitionList': PARTITION_LIST, 'itemCountByFolder': count}
