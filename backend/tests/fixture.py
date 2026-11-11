"""What the tests build on: a project whose migration schema is written on disk in the form react-doc
keeps a frontend object (so no react-doc runs), and two local databases from the example."""
from __future__ import annotations

import os
import shutil
import tempfile

import yaml

from dmt.core.project import project_init
from dmt.core.resource import ConnectionStore, DatabaseStore
from dmt.example.build import illustration_item_list, local_database_create, real_enrich, seed_rows
from dmt.schema.migration_model import TYPE_REAL, model_build
from dmt.schema.database_object import DatabaseObject
from dmt.schema.schema_check import schema_of_model
from dmt.util.fileio import hash_text, text_write_atomic, yaml_write_atomic
from dmt.util.ids import id_new


def item_write(folder: str, item_id: str, text: str, owner: dict) -> None:
    version = id_new()
    yaml_write_atomic(os.path.join(folder, item_id, 'item.yaml'), {
        'itemId': item_id, 'lang': 'yaml', 'fileExt': 'yaml', 'owner': owner, 'versionIdHead': version, 'isDeleted': False,
        'versionList': [{'versionId': version, 'hash': hash_text(text), 'size': len(text.encode('utf-8'))}]})
    text_write_atomic(os.path.join(folder, item_id, f'{version}.yaml'), text)


def object_write(doc_dir: str, item_list: list, type_id: str = TYPE_REAL, name: str = 'migration') -> str:
    """a frontend object folder as react-doc writes one: object.yaml, the entry, the items in the
    partition example with their item list"""
    object_id = id_new()
    folder = os.path.join(doc_dir, '.doc-page', 'object-frontend', f'{object_id}--{type_id}')
    entry_id = id_new()
    item_write(os.path.join(folder, 'item'), entry_id, yaml.safe_dump({'name': name, 'type': type_id, 'description': '', 'metadata': {}}),
               {'ref': f'frontend:{object_id}', 'role': 'entry'})
    record_list = []
    for item in item_list:
        item_id = id_new()
        item_write(os.path.join(folder, 'item', 'example'), item_id, yaml.safe_dump(item['data'], allow_unicode=True, sort_keys=False),
                   {'ref': f'frontend:{object_id}'})
        record_list.append({'key': item['key'], 'kind': item['kind'], 'itemId': item_id, 'name': item['name'], 'pathList': item['pathList']})
    yaml_write_atomic(os.path.join(folder, 'item', 'example', 'item-list.yaml'), {'assetList': record_list})
    yaml_write_atomic(os.path.join(folder, 'object.yaml'), {'id': object_id, 'entry': entry_id})
    return object_id


class ExampleProject:
    """a temporary project of the example: schema on disk, local databases, bound connections, their tables read by a scan"""

    def __init__(self, row_count: int = 60, is_snapshot: bool = True):
        self.root = tempfile.mkdtemp(prefix='dmt-test-')
        self.project = project_init(self.root, 'test')
        item_list = real_enrich(illustration_item_list())
        self.object_id = object_write(self.project.doc_dir, item_list)
        self.project.update({'schema': {'object': f'frontend:{self.object_id}', 'category': 'example'}})
        model = model_build('example', [{**item, 'path': item['pathList'][0]} for item in item_list])
        row = seed_rows(row_count)
        for db in ('legacy', 'cloud'):
            local_database_create(self.project.path('local-db', db), schema_of_model(model, db), row.get(db, {}))
        connections = ConnectionStore(self.project)
        connections.create({'id': 'legacy-local', 'method': 'local', 'url': './local-db/legacy'})
        connections.create({'id': 'cloud-local', 'method': 'local', 'url': './local-db/cloud'})
        databases = DatabaseStore(self.project)
        databases.create({'id': 'legacy', 'side': 'source', 'connection': 'legacy-local'})
        databases.create({'id': 'cloud', 'side': 'target', 'connection': 'cloud-local'})
        if is_snapshot:
            DatabaseObject(self.project, 'legacy').scan_run('scan-all')
            DatabaseObject(self.project, 'cloud').scan_run('scan-all')

    def close(self) -> None:
        from dmt.driver.local import local_store_forget
        for db in ('legacy', 'cloud'):
            local_store_forget(self.project.path('local-db', db))
        shutil.rmtree(self.root, ignore_errors=True)
