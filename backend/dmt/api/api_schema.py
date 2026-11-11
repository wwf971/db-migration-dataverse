"""The apis of the migration schema (doc/dmt_impl_schema.md)."""
from __future__ import annotations

import os
from typing import Dict, List, Optional

from dmt.api.registry import api
from dmt.core.error import invalid
from dmt.core.resource import DatabaseStore
from dmt.plan.derive import schema_model_read
from dmt.schema.frontend_object import FrontendObject, object_list
from dmt.schema.migration_model import MIGRATION_KIND_LIST, category_of
from dmt.schema.schema_write import schema_copy, schema_create, schema_import
from dmt.schema.database_object import DatabaseObject
from dmt.schema.schema_check import schema_check


@api('schema/get', 'the migration schema: its object, the model of its category, the categories it has')
def api_schema_get(ctx, category: Optional[str] = None):
    project = ctx.project
    if not project.schema.get('object'):
        return {'isBound': False, 'objectList': object_list(project.doc_dir) if os.path.isdir(project.doc_dir) else []}
    obj, model = schema_model_read(project, category)
    category_count: Dict[str, int] = {}
    for record in obj.asset_list:
        one = category_of((record.get('pathList') or [''])[0])
        if one:
            category_count[one] = category_count.get(one, 0) + 1
    return {'isBound': True, 'object': obj.describe(), 'model': model.describe(), 'categoryCount': category_count,
            'category': model.category}


@api('schema/object/list', 'the frontend objects of the doc page of the project')
def api_schema_object_list(ctx):
    return {'objectList': object_list(ctx.project.doc_dir)}


@api('schema/bind', 'which object of the doc page is the migration schema, and the category plans read')
def api_schema_bind(ctx, object: str, category: str = 'real'):
    FrontendObject(ctx.project.doc_dir, object)
    ctx.project.update({'schema': {'object': object if object.startswith('frontend:') else f'frontend:{object}', 'category': category}})
    return ctx.project.describe()


@api('schema/create', 'a new migration schema: a frontend object of the type db-migration.project-real, made by react-doc')
def api_schema_create(ctx, name: str, description: str = '', category: str = 'real'):
    return schema_create(ctx.project, name, description, category)


@api('schema/item/list', 'the items of the migration schema of a category, by kind; with isData, each with its data (what the scenes of the schema are drawn from)')
def api_schema_item_list(ctx, category: Optional[str] = None, kind: Optional[str] = None, isData: bool = False):
    project = ctx.project
    obj, model = schema_model_read(project, category)
    key_list = ('key', 'kind', 'itemId', 'name', 'path', 'partition', 'status') + (('data',) if isData else ())
    out = []
    for item in obj.item_list([kind] if kind else None):
        if category_of(item['path']) != model.category:
            continue
        out.append({key: item.get(key) for key in key_list})
    return {'itemList': out, 'kindList': MIGRATION_KIND_LIST, 'category': model.category}


@api('schema/item/get', 'one item of the migration schema with its data')
def api_schema_item_get(ctx, key: str):
    obj, _ = schema_model_read(ctx.project)
    found = next((item for item in obj.item_list() if item['key'] == key), None)
    if not found:
        raise invalid(f'the migration schema has no item {key}')
    return found


@api('schema/check', 'the tables of the migration schema of one database against what was read of it: what the database does not have')
def api_schema_check(ctx, database: str, category: Optional[str] = None):
    project = ctx.project
    _, model = schema_model_read(project, category)
    db = DatabaseStore(project).get(database)['schemaDb']
    found = DatabaseObject(project, database).schema_known()
    if not found['meta']['time']:
        raise invalid('nothing was read from the database yet: run a scan (Scan: tables of the migration schema)')
    problem_list = schema_check(model, db, found['schema'])
    return {'database': database, 'schemaDb': db, 'schemaRead': found['meta'], 'tableCount': len(model.table_list_of(db)),
            'problemList': problem_list, 'errorCount': sum(1 for one in problem_list if one['level'] == 'error')}


@api('schema/import', 'tables of a database as they were read last written into the migration schema as its items (created, or updated)')
def api_schema_import(ctx, database: str, tableList: List[str], category: Optional[str] = None, isUpdate: bool = True):
    return schema_import(ctx.project, database, tableList, category, isUpdate)


@api('schema/copy', 'the items of a category of another frontend object copied into the migration schema')
def api_schema_copy(ctx, fromDocPage: str, fromObject: str, fromCategory: str = 'example', toCategory: str = 'example',
                    partition: Optional[str] = None, keyMap: Optional[dict] = None):
    return schema_copy(ctx.project, os.path.abspath(os.path.expanduser(fromDocPage)), fromObject, fromCategory, toCategory, partition, keyMap)
