"""A project of the layout before the workspace object, adopted when met (doc/dmt_impl_project.md#the-layout-before).

Before, every resource was a yaml file of its own (database/, connection/, pool/), what was read from a
database a frontend object per database (type db-migration.database), plans and executions folders of
another model (plan/, execution/). Adopting:

    connection/{id}.yaml, database/{id}.yaml, pool/{id}.yaml   items of the workspace object, in real; what
                                                               the example of then made (isExample) is not
                                                               adopted: an example is added anew, of a type
                                                               (doc/dmt_impl_example.md); side, schemaDb,
                                                               object of a database dropped
    the object of each database                                its items moved into the workspace object under
                                                               the key of the database, with every version;
                                                               the object marked deleted (its folder stays)
    database/, connection/, pool/, plan/, execution/           moved to .legacy/{time}/: plans and executions of
                                                               the model before are not adopted

The migration schema of the model before (an object of db-migration.project-real) is left as it is:
it is no longer read, and may be imported as a diagram (doc/dmt_core_diagram.md).
"""
from __future__ import annotations

import os
import shutil
from typing import List

from dmt.util.fileio import yaml_read, yaml_write_atomic
from dmt.util.ids import time_stamp

LEGACY_FOLDER_LIST = ['connection', 'database', 'pool', 'plan', 'execution']


def legacy_adopt_if_needed(project) -> None:
    if not any(os.path.isdir(project.path(name)) for name in LEGACY_FOLDER_LIST):
        return
    legacy_adopt(project)


def _yaml_list(folder: str) -> List[dict]:
    if not os.path.isdir(folder):
        return []
    out = []
    for name in sorted(os.listdir(folder)):
        if name.endswith('.yaml') and not name.startswith('.'):
            data = yaml_read(os.path.join(folder, name), {}) or {}
            if isinstance(data, dict):
                data['id'] = name[:-5]
                out.append(data)
    return out


def legacy_adopt(project) -> dict:
    from dmt.core.workspace_object import FOLDER_REAL
    from dmt.schema.frontend_object import FrontendObject
    from dmt.schema.frontend_object_write import ObjectWriter, partition_ensure

    workspace = project.workspace
    report = {'connection': 0, 'database': 0, 'pool': 0, 'readingItem': 0, 'exampleLeft': 0, 'movedTo': ''}

    def put(kind: str, record: dict, drop=()) -> None:
        rid = str(record['id'])
        if record.get('isExample'):
            report['exampleLeft'] += 1
            return
        if workspace.has(rid):
            return
        body = {key: value for key, value in record.items() if key not in ('id', 'isExample', *drop) and value is not None}
        workspace.put(kind, rid, body, partition=FOLDER_REAL, name=str(record.get('name') or rid),
                      path_list=[f'/{kind}/{rid}'], note='adopted from the layout before')
        report[kind] += 1

    for record in _yaml_list(project.path('connection')):
        put('connection', record)
    database_list = _yaml_list(project.path('database'))
    for record in database_list:
        put('database', record, drop=('side', 'schemaDb', 'object'))
    for record in _yaml_list(project.path('pool')):
        put('pool', record)

    # what was read from each database: its items moved under the key of the database, with their versions
    for record in database_list:
        ref = record.get('object')
        if not ref or record.get('isExample'):
            continue
        try:
            old = FrontendObject(project.doc_dir, ref)
        except Exception:
            continue
        db = str(record['id'])
        partition = FOLDER_REAL
        writer = workspace.writer()
        partition_ensure(writer.obj, partition)
        list_file = writer._list_file(partition)
        record_list = writer._list_read(list_file)
        key_seen = {one.get('key') for one in workspace.records()}
        for asset in old.asset_list:
            source_dir = old.item_dir_of(asset['itemId'])
            key = f'{db}.{asset["key"]}'
            if not source_dir or key in key_seen:
                continue
            target_dir = os.path.join(writer.obj.item_dir, partition, asset.get('kind') or 'item', asset['itemId'])
            os.makedirs(os.path.dirname(target_dir), exist_ok=True)
            shutil.move(source_dir, target_dir)
            meta = yaml_read(os.path.join(target_dir, 'item.yaml'), {}) or {}
            meta['owner'] = {'ref': writer.obj.ref}
            yaml_write_atomic(os.path.join(target_dir, 'item.yaml'), meta)
            suffix = asset['key'].replace('canvas.', 'canvas/')
            record_list.append({'key': key, 'kind': asset.get('kind'), 'itemId': asset['itemId'], 'name': asset.get('name') or asset['key'],
                                'pathList': [f'/database/{db}/{suffix}']})
            report['readingItem'] += 1
        writer._list_write(list_file, record_list)
        workspace.reread()
        summary = {key: value for key, value in (old.entry.get('metadata') or {}).items() if key != 'database'}
        by_id = dict(workspace.metadata.get('databaseById') or {})
        by_id[db] = summary
        workspace.metadata_set({'databaseById': by_id})
        ObjectWriter(project.doc_dir, old.id).object_delete()

    # the folders of the layout before, kept aside
    stamp = time_stamp().replace(':', '').replace('-', '')[:15]
    aside = project.path('.legacy', stamp)
    for name in LEGACY_FOLDER_LIST:
        folder = project.path(name)
        if os.path.isdir(folder):
            os.makedirs(aside, exist_ok=True)
            shutil.move(folder, os.path.join(aside, name))
            report['movedTo'] = os.path.relpath(aside, project.root)
    data = dict(project.data)
    for key in ('schema',):
        data.pop(key, None)
    if data != project.data:
        project.update({'schema': None})
    return report
