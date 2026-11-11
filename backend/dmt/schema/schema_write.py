"""Writing the migration schema, through react-doc (doc/dmt_impl_schema.md#writing-the-migration-schema).

    schema_create      a new frontend object of the type db-migration.project-real, bound to the project
    schema_import      tables of a database as read become schema-table items (and their option sets schema-choice
                       items), or update the items there are: the migration schema starts from what the
                       database really has
    schema_copy        the items of a category of another object (the illustration's /example) copied into
                       the project's object, under a category of its own
"""
from __future__ import annotations

from typing import Dict, List, Optional

import yaml

from dmt.core.error import invalid, not_found
from dmt.core.project import Project
from dmt.core.resource import DatabaseStore
from dmt.docpage.bridge import DocApi, DocServer
from dmt.schema.frontend_object import FrontendObject
from dmt.schema.migration_model import TYPE_REAL, category_of, path_build
from dmt.schema.snapshot_format import CHOICE_TYPE_SET, LOOKUP_TYPE_SET, TYPE_LABEL_BY_TYPE, SchemaIndex
from dmt.util.fileio import yaml_dump

SYSTEM_COLUMN_SKIP = {'versionnumber', 'timezoneruleversionnumber', 'utcconversiontimezonecode', 'createdonbehalfby', 'modifiedonbehalfby',
                      'owningbusinessunit', 'owninguser', 'owningteam', 'overriddencreatedon'}


def key_prefix_of(category: str) -> str:
    return {'example': 'ex'}.get(category, category)


def _api(project: Project) -> DocApi:
    return DocServer(project).api()


def schema_create(project: Project, name: str, description: str = '', category: str = 'real') -> dict:
    api = _api(project)
    object_id = api.object_create(TYPE_REAL, name, description)
    project.update({'schema': {'object': f'frontend:{object_id}', 'category': category}})
    return {'object': f'frontend:{object_id}', 'category': category}


def _partition_of(obj: FrontendObject, category: str) -> Optional[str]:
    for record in obj.asset_list:
        if record.get('partition') and category_of((record.get('pathList') or [''])[0]) == category:
            return record['partition']
    return None


def item_text(data: dict) -> str:
    return yaml_dump(data)


def table_item_build(index: SchemaIndex, logical: str, db: str, table_key_by_logical: Dict[str, str], choice_key_of, choice_needed: Dict[str, dict],
                     column_skip=SYSTEM_COLUMN_SKIP, is_external_named: bool = False, choice_type_set=('Picklist',), table_name_of=None) -> dict:
    """a table of a schema as read in the shape of a schema-table item (what the views of the migration draw).
    A lookup names the item of the table it refers to when table_key_by_logical has it, else the table
    by its logical name (lookupTable; with is_external_named also lookupTableName, its display name,
    which table_name_of answers for a table the schema does not hold).
    The option sets its columns use are collected into choice_needed, by the key choice_key_of gives:
    those of the column types of choice_type_set (a canvas draws every one, state and status too)"""
    table = index.table(logical)
    column_list = []
    for column in table.get('columnList') or []:
        if column['logical'] in column_skip:
            continue
        one = {'id': column['logical'], 'name': column.get('name') or column['logical'], 'logical': column['logical'],
               'type': TYPE_LABEL_BY_TYPE.get(column.get('type'), column.get('type'))}
        if column['logical'] == table.get('primaryId'):
            one['key'] = 'PK'
            one['isRequired'] = True
        elif column.get('type') in LOOKUP_TYPE_SET:
            one['key'] = 'FK'
            target = (column.get('targetList') or [None])[0]
            if target in table_key_by_logical:
                one['lookup'] = table_key_by_logical[target]
            elif target:
                one['lookupTable'] = target
                if is_external_named:
                    one['lookupTableName'] = (index.table(target) or {}).get('name') or (table_name_of(target) if table_name_of else '') or target
        if column.get('isRequired') and column['logical'] != table.get('primaryId'):
            one['isRequired'] = True
        if column.get('maxLength'):
            one['maxLength'] = column['maxLength']
        if column.get('type') in CHOICE_TYPE_SET and column.get('choice') in index.choice_by_name and column.get('type') in choice_type_set:
            choice = index.choice_by_name[column['choice']]
            key = choice_key_of(choice)
            one['choice'] = key
            choice_needed[key] = choice
        column_list.append(one)
    data = {'db': db, 'logical': logical, 'name': table.get('name') or logical, 'entitySet': table.get('entitySet'),
            'primaryId': table.get('primaryId'), 'columnList': column_list}
    if table.get('isIntersect'):
        data['isIntersect'] = True
    return data


def choice_item_build(choice: dict, db: str) -> dict:
    data = {'db': db, 'logical': choice['name'], 'name': choice.get('displayName') or choice['name'],
            'optionList': [{'value': option.get('value'), 'label': option.get('label')} for option in choice.get('optionList') or []]}
    if not choice.get('isGlobal'):
        data['isGlobal'] = False
    return data


def schema_import(project: Project, database_id: str, table_list: List[str], category: Optional[str] = None,
                  is_update: bool = True) -> dict:
    """tables of a database, as they were read last, written as items of the migration schema"""
    ref = project.schema.get('object')
    if not ref:
        raise invalid('the project names no migration schema (schema/create or schema/bind)')
    category = category or project.schema.get('category') or 'real'
    database = DatabaseStore(project).get(database_id)
    db = database['schemaDb']
    from dmt.schema.database_object import DatabaseObject
    index = SchemaIndex(DatabaseObject(project, database_id).schema_known()['schema'])
    obj = FrontendObject(project.doc_dir, ref)
    prefix = key_prefix_of(category)
    item_by_path = {record['pathList'][0]: record for record in obj.asset_list if record.get('pathList')}
    table_key_by_logical: Dict[str, str] = {}
    for record in obj.asset_list:
        path = (record.get('pathList') or [''])[0]
        if record.get('kind') == 'schema-table' and path.startswith(f'/{category}/schema/{db}/table/'):
            table_key_by_logical[path.rsplit('/', 1)[1]] = record['key']
    for logical in table_list:
        if not index.table(logical):
            raise not_found(f'the table {logical} of {database.get("name") or database_id} was not read yet: read it on a canvas, or run a scan')
        table_key_by_logical.setdefault(logical, f'{prefix}.{db}.table.{logical}')
    api = _api(project)
    partition = _partition_of(obj, category)
    written = {'created': [], 'updated': [], 'skipped': []}
    choice_needed: Dict[str, dict] = {}
    for logical in table_list:
        data = table_item_build(index, logical, db, table_key_by_logical, lambda choice: f'{prefix}.{db}.choice.{choice["name"]}', choice_needed)
        path = path_build(category, 'schema-table', {'db': db, 'logical': logical})
        _write_one(api, obj, item_by_path, path, 'schema-table', table_key_by_logical[logical], data['name'], data, partition, is_update, written)
    for key, choice in choice_needed.items():
        data = choice_item_build(choice, db)
        path = path_build(category, 'schema-choice', {'db': db, 'logical': choice['name']})
        _write_one(api, obj, item_by_path, path, 'schema-choice', key, choice['name'], data, partition, is_update, written)
    return written


def _write_one(api: DocApi, obj: FrontendObject, item_by_path: dict, path: str, kind: str, key: str, name: str, data: dict,
               partition: Optional[str], is_update: bool, written: dict) -> None:
    record = item_by_path.get(path)
    if record:
        if not is_update:
            written['skipped'].append(path)
            return
        head = obj.asset_head(record['itemId'])
        old = yaml.safe_load(obj.asset_text(record['itemId']) or '') or {}
        merged = {**old, **data}
        if merged == old:
            written['skipped'].append(path)
            return
        api.item_update(record['itemId'], item_text(merged), head.get('hash'), note='updated from the schema of the database as read')
        written['updated'].append(path)
        return
    api.asset_create(obj.id, kind, item_text(data), key=key, name=name, path_list=[path], partition=partition)
    written['created'].append(path)


def schema_copy(project: Project, from_doc_dir: str, from_object: str, from_category: str, to_category: str,
                partition: Optional[str] = None, key_map: Optional[Dict[str, str]] = None) -> dict:
    """the items of a category of another object copied into the project's object: keys kept (or a
    prefix replaced by key_map, when the category is copied within one object), paths moved to the
    new category"""
    ref = project.schema.get('object')
    if not ref:
        raise invalid('the project names no migration schema (schema/create or schema/bind)')
    source = FrontendObject(from_doc_dir, from_object)
    target = FrontendObject(project.doc_dir, ref)
    key_map = key_map or {}

    def key_of(key: str) -> str:
        for old, new in key_map.items():
            if key.startswith(old):
                return new + key[len(old):]
        return key

    def rewrite(value):
        if isinstance(value, str) and any(value.startswith(old) for old in key_map):
            return key_of(value)
        if isinstance(value, list):
            return [rewrite(one) for one in value]
        if isinstance(value, dict):
            return {k: rewrite(v) for k, v in value.items()}
        return value
    api = _api(project)
    key_set = {record['key'] for record in target.asset_list}
    path_set = {path for record in target.asset_list for path in record.get('pathList') or []}
    out = {'created': [], 'skipped': []}
    for item in source.item_list():
        if category_of(item['path']) != from_category or item['status'] != 'found':
            continue
        key = key_of(item['key'])
        path_list = [f'/{to_category}' + path[len(from_category) + 1:] for path in item['pathList']]
        if key in key_set or any(path in path_set for path in path_list):
            out['skipped'].append(path_list[0] if path_list else key)
            continue
        api.asset_create(target.id, item['kind'], item_text(rewrite(item['data'])), key=key, name=item['name'], path_list=path_list,
                         partition=partition)
        out['created'].append(path_list[0] if path_list else key)
    return out
