"""The apis of what was read from a database (doc/dmt_core_database.md#readings): the
names of its tables and its option sets, its scans, its canvases. Renaming is resource/rename
(api_project.py), as for every resource."""
from __future__ import annotations

from typing import List, Optional

from dmt.api.registry import api
from dmt.core.error import not_found
from dmt.schema.database_object import KIND_CHOICE_LIST, KIND_TABLE_LIST, DatabaseObject, canvas_list_all, scan_progress_get
from dmt.schema.schema_check import table_view


def _schema_table_set(project, database: dict) -> set:
    """the logical names of the tables of this database a migration schema of the workspace freezes"""
    from dmt.mig.mig_schema import schema_table_list_of_database
    try:
        return set(schema_table_list_of_database(project, database['id']))
    except Exception:
        return set()


def _full(ctx, known: DatabaseObject, canvas_id: str, version: Optional[str] = None, table_scope: Optional[dict] = None, choice_scope: Optional[dict] = None) -> dict:
    table_set = _schema_table_set(ctx.project, known.database)
    return {**known.canvas_view(canvas_id, table_set, version, table_scope, choice_scope), 'isSchemaBound': bool(table_set)}


# ---------- the names of the tables and the option sets

@api('database/table/list', 'the names of every table of a database as they were listed last ({ time: null } when never): what a search of tables reads; with isRead, each says whether its columns were read')
def api_database_table_list(ctx, id: str, isRead: bool = True):
    known = DatabaseObject(ctx.project, id)
    doc = known.name_list_get(KIND_TABLE_LIST) or {}
    read_time = known.reading_active()['tableTime'] if isRead else {}
    return {**known.name_list_summary(KIND_TABLE_LIST), 'change': doc.get('change'),
            'tableList': [{**one, 'timeRead': read_time.get(one['logical'])} for one in doc.get('itemList') or []]}


@api('database/table/get', 'one table with its columns, option sets and relationships: as read last, or (never read, or isLive) read from the database now')
def api_database_table_get(ctx, id: str, table: str, isLive: bool = False):
    found = DatabaseObject(ctx.project, id).table_read(table, isLive)
    return {**found, 'view': table_view(found['table'])}


@api('database/choice/list', 'the option sets of a database: the global ones as they were listed last, and the local ones of the tables read')
def api_database_choice_list(ctx, id: str):
    known = DatabaseObject(ctx.project, id)
    doc = known.name_list_get(KIND_CHOICE_LIST) or {}
    out = {}
    for choice in known.reading_active()['schema']['choiceList']:
        out.setdefault(choice['name'], {'name': choice['name'], 'displayName': choice.get('displayName') or '', 'isGlobal': bool(choice.get('isGlobal')),
                                        'optionCount': len(choice.get('optionList') or [])})
    return {**known.name_list_summary(KIND_CHOICE_LIST), 'change': doc.get('change'), 'choiceList': sorted(out.values(), key=lambda one: (not one['isGlobal'], one['name']))}


@api('database/choice/get', 'one option set with its options, and the columns of the tables read that use it')
def api_database_choice_get(ctx, id: str, name: str):
    known = DatabaseObject(ctx.project, id)
    schema = known.reading_active()['schema']
    choice = next((one for one in schema['choiceList'] if one['name'] == name), None)
    if not choice:
        raise not_found(f'no option set {name} was read from the database')
    use_list = [{'table': table['logical'], 'tableName': table.get('name') or '', 'column': column['logical'], 'columnName': column.get('name') or ''}
                for table in schema['tableList'] for column in table.get('columnList') or [] if column.get('choice') == name]
    return {'choice': choice, 'useList': use_list}


# ---------- scans

@api('database/action/list', 'the scans of a database, each with what it made last')
def api_database_action_list(ctx, id: str):
    known = DatabaseObject(ctx.project, id)
    return {'actionList': known.action_list(), 'progress': scan_progress_get(ctx.project, id)}


@api('database/action/run', 'a scan run now: the names of the tables or the option sets (a new version of the list), or tables read into the canvas of the scan; param: the parameters of the option-set scan { scope, columns }')
def api_database_action_run(ctx, id: str, action: str, param: Optional[dict] = None):
    out = DatabaseObject(ctx.project, id).scan_run(action, param=param)
    if out.get('canvas'):
        out = {**out, 'canvas': {key: out['canvas'].get(key) for key in ('id', 'name', 'time', 'origin', 'action')}}
    return out


@api('database/action/progress', 'what a scan running on a database is at: { action, done, total, table }, or null')
def api_database_action_progress(ctx, id: str):
    return {'progress': scan_progress_get(ctx.project, id)}


# ---------- the versions of a data item

@api('database/item/version/list', 'the versions of a data item of a database (key: table-list, choice-list, canvas.{id}), the latest first, the head marked')
def api_database_item_version_list(ctx, id: str, key: str):
    return {'key': key, 'versionList': DatabaseObject(ctx.project, id).item_version_list(key)}


@api('database/item/get', 'a data item of a database as the asset layer keeps it: its record, its item file, its versions, its events, and the start of the data of one version (the head without one)')
def api_database_item_get(ctx, id: str, key: str, version: Optional[str] = None):
    return DatabaseObject(ctx.project, id).item_detail(key, version)


@api('database/item/head/set', 'the head of a data item moved to one of its versions: what is read from now on; a later reading is made from it')
def api_database_item_head_set(ctx, id: str, key: str, version: str):
    return {'key': key, 'versionList': DatabaseObject(ctx.project, id).item_head_set(key, version)}


@api('database/item/version/remove', 'a version of a data item removed for good: never its head, never its only one')
def api_database_item_version_remove(ctx, id: str, key: str, version: str):
    return {'key': key, 'versionList': DatabaseObject(ctx.project, id).item_version_remove(key, version)}


# ---------- canvases

@api('canvas/list', 'the canvases: of one database, or of every one')
def api_canvas_list(ctx, database: Optional[str] = None):
    return {'canvasList': DatabaseObject(ctx.project, database).canvas_summary_list() if database else canvas_list_all(ctx.project)}


@api('canvas/get', 'a canvas with what it draws: its tables and option sets as items, the tables they look up outside it, how it is drawn, its changes and versions; version: one of its versions (its head without one); tableScope, choiceScope: scopes of the database { scope, groupList? } narrowing what is drawn to what is of concern')
def api_canvas_get(ctx, database: str, id: str, version: Optional[str] = None, tableScope: Optional[dict] = None, choiceScope: Optional[dict] = None):
    return _full(ctx, DatabaseObject(ctx.project, database), id, version, tableScope, choiceScope)


@api('canvas/create', 'a canvas of a person on a database, empty or with tables read now')
def api_canvas_create(ctx, database: str, name: str = '', tableList: Optional[List[str]] = None, description: str = ''):
    known = DatabaseObject(ctx.project, database)
    doc = known.canvas_create(name, description, tableList)
    return {'id': doc['id'], 'database': known.id, 'name': doc['name'], 'isExample': known.is_example}


@api('canvas/update', 'the name, the description of a canvas, whether the system columns are drawn; answers what it draws now')
def api_canvas_update(ctx, database: str, id: str, name: Optional[str] = None, description: Optional[str] = None, isSystemColumnShown: Optional[bool] = None):
    known = DatabaseObject(ctx.project, database)
    known.canvas_update(id, {'name': name, 'description': description, 'isSystemColumnShown': isSystemColumnShown})
    return _full(ctx, known, id)


@api('canvas/table/add', 'tables read from the database now and put on a canvas of a person; answers what it draws now')
def api_canvas_table_add(ctx, database: str, id: str, tableList: List[str]):
    known = DatabaseObject(ctx.project, database)
    known.canvas_table_add(id, tableList)
    return _full(ctx, known, id)


@api('canvas/table/remove', 'tables taken off a canvas of a person; answers what it draws now')
def api_canvas_table_remove(ctx, database: str, id: str, tableList: List[str]):
    known = DatabaseObject(ctx.project, database)
    known.canvas_table_remove(id, tableList)
    return _full(ctx, known, id)


@api('canvas/save', 'how a canvas of a person is drawn (a diagram), and with tableList the tables it still holds; a new version')
def api_canvas_save(ctx, database: str, id: str, diagram: Optional[dict] = None, tableList: Optional[List[str]] = None):
    known = DatabaseObject(ctx.project, database)
    known.canvas_save(id, diagram, tableList)
    return _full(ctx, known, id)


@api('canvas/refresh', 'a canvas read again from the database: a new version, with what changed (tables gone, columns added, removed, changed, options)')
def api_canvas_refresh(ctx, database: str, id: str):
    known = DatabaseObject(ctx.project, database)
    known.canvas_refresh(id)
    return _full(ctx, known, id)


@api('canvas/duplicate', 'a copy of a canvas a person may change, under another name')
def api_canvas_duplicate(ctx, database: str, id: str, name: str = ''):
    known = DatabaseObject(ctx.project, database)
    doc = known.canvas_duplicate(id, name)
    return {'id': doc['id'], 'database': known.id, 'name': doc['name'], 'isExample': known.is_example}


@api('canvas/remove', 'a canvas removed')
def api_canvas_remove(ctx, database: str, id: str):
    DatabaseObject(ctx.project, database).canvas_remove(id)
    return {}
